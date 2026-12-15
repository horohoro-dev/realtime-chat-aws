import type { components } from "./schema.d.ts";

type Message = components["schemas"]["Message"];

// ALB のアイドルタイムアウト（60秒）と、CloudFront の約10分の制限より短くする
export const PING_INTERVAL_MS = 30_000;
// 再接続の待ち時間。接続が拒まれ続けるとき（ログアウトした、メンバーでなくなった）に備え、1秒から倍にして30秒で止める
export const RECONNECT_BASE_DELAY_MS = 1000;
export const RECONNECT_MAX_DELAY_MS = 30_000;

type SocketLocation = Pick<Location, "protocol" | "host">;

type RoomSocketHandlers = {
  // つながるたびに呼ぶ。つながっていない間に送られたメッセージは、WebSocket では届かない
  onOpen: () => void;
  onMessage: (message: Message) => void;
  // 添付の状態が変わったメッセージ。ほかの人には、本文が空のメッセージがこれで初めて届くことがある
  onMessageUpdated: (message: Message) => void;
  // 切れたとき、つなぐのを拒まれたときに呼ぶ。返した関数で閉じたときは呼ばない
  onClose: () => void;
};

// 画面と同じオリジンにつなぐ。CloudFront と vite の proxy が /ws を Django に転送する
export function roomSocketUrl(roomId: number, location: SocketLocation = window.location): string {
  const protocol = location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${location.host}/ws/rooms/${roomId}/`;
}

export function reconnectDelay(failures: number): number {
  return Math.min(RECONNECT_BASE_DELAY_MS * 2 ** failures, RECONNECT_MAX_DELAY_MS);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isMessage(value: unknown): value is Message {
  return (
    isRecord(value) &&
    typeof value.id === "number" &&
    typeof value.body === "string" &&
    typeof value.created_at === "string" &&
    Array.isArray(value.attachments) &&
    isRecord(value.sender) &&
    typeof value.sender.id === "number" &&
    typeof value.sender.public_id === "string" &&
    typeof value.sender.display_name === "string"
  );
}

export type RoomEvent = { type: "message" | "message.updated"; message: Message };

// サーバーが送るのは {"type": "message", "message": ...}、{"type": "message.updated", "message": ...}、
// {"type": "pong"}。メッセージの2つの種類のほかは undefined を返す
export function parseRoomEvent(data: unknown): RoomEvent | undefined {
  if (typeof data !== "string") {
    return undefined;
  }
  try {
    const event: unknown = JSON.parse(data);
    if (!(isRecord(event) && isMessage(event.message))) {
      return undefined;
    }
    if (event.type === "message" || event.type === "message.updated") {
      return { type: event.type, message: event.message };
    }
    return undefined;
  } catch {
    return undefined;
  }
}

type ConnectionState = {
  socket: WebSocket | undefined;
  failures: number;
  stopped: boolean;
  pingTimer: ReturnType<typeof setInterval> | undefined;
  reconnectTimer: ReturnType<typeof setTimeout> | undefined;
};

// ルームの WebSocket につなぐ。切れると、待ってから新しい接続を張る。
// 返す関数は、接続を閉じ、ping と再接続のタイマーを止める
export function openRoomSocket(roomId: number, handlers: RoomSocketHandlers): () => void {
  const state: ConnectionState = {
    socket: undefined,
    failures: 0,
    stopped: false,
    pingTimer: undefined,
    reconnectTimer: undefined,
  };

  function stopPing() {
    clearInterval(state.pingTimer);
    state.pingTimer = undefined;
  }

  function connect() {
    const socket = new WebSocket(roomSocketUrl(roomId));
    state.socket = socket;
    socket.onopen = () => {
      state.failures = 0;
      state.pingTimer = setInterval(() => {
        socket.send(JSON.stringify({ type: "ping" }));
      }, PING_INTERVAL_MS);
      handlers.onOpen();
    };
    socket.onmessage = (event: MessageEvent) => {
      const roomEvent = parseRoomEvent(event.data);
      if (roomEvent?.type === "message") {
        handlers.onMessage(roomEvent.message);
      }
      if (roomEvent?.type === "message.updated") {
        handlers.onMessageUpdated(roomEvent.message);
      }
    };
    // 拒まれたときも、つないだ後に切れたときも close が来る
    socket.onclose = () => {
      stopPing();
      if (state.stopped) {
        return;
      }
      const delay = reconnectDelay(state.failures);
      state.failures += 1;
      state.reconnectTimer = setTimeout(connect, delay);
      handlers.onClose();
    };
  }

  connect();

  return () => {
    state.stopped = true;
    stopPing();
    clearTimeout(state.reconnectTimer);
    const socket = state.socket;
    if (socket === undefined) {
      return;
    }
    // つながる前に閉じると、ブラウザがコンソールに誤りを出すので、つながってから閉じる
    if (socket.readyState === WebSocket.CONNECTING) {
      socket.onmessage = null;
      socket.onopen = () => {
        socket.close();
      };
      return;
    }
    socket.close();
  };
}
