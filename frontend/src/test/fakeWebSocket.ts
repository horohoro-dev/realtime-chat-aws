import { vi } from "vitest";

export type FakeWebSocket = {
  url: string;
  // 画面が送った JSON を読んだ値
  sent: unknown[];
  closedByClient: boolean;
  // WebSocket の readyState と同じ値。openSocket で OPEN になる
  readyState: number;
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  send: (data: string) => void;
  close: () => void;
};

const CONNECTING = 0;
const OPEN = 1;
const CLOSED = 3;

const created: { sockets: FakeWebSocket[] } = { sockets: [] };

function createFakeWebSocket(url: string): FakeWebSocket {
  const socket: FakeWebSocket = {
    url,
    sent: [],
    closedByClient: false,
    readyState: CONNECTING,
    onopen: null,
    onmessage: null,
    onclose: null,
    send: (data) => {
      socket.sent = [...socket.sent, JSON.parse(data)];
    },
    close: () => {
      socket.closedByClient = true;
      socket.readyState = CLOSED;
    },
  };
  created.sockets = [...created.sockets, socket];
  return socket;
}

// new WebSocket(url) で作られた偽の接続を、作られた順に記録する。
// 偽の接続は、テストが openSocket などを呼ぶまで何も起こさない
export function installFakeWebSocket() {
  created.sockets = [];
  const fakeWebSocketClass = Object.assign(
    vi.fn(function constructFakeWebSocket(url: string) {
      return createFakeWebSocket(url);
    }),
    { CONNECTING, OPEN, CLOSED },
  );
  vi.stubGlobal("WebSocket", fakeWebSocketClass);
}

export function fakeSockets(): FakeWebSocket[] {
  return created.sockets;
}

export function latestSocket(): FakeWebSocket {
  const socket = created.sockets.at(-1);
  if (socket === undefined) {
    throw new Error("WebSocket の接続が作られていません");
  }
  return socket;
}

export function openSocket(socket: FakeWebSocket) {
  socket.readyState = OPEN;
  socket.onopen?.(new Event("open"));
}

export function receiveOnSocket(socket: FakeWebSocket, data: unknown) {
  socket.onmessage?.(new MessageEvent("message", { data: JSON.stringify(data) }));
}

// サーバーが閉じたとき、つなぐのを拒んだとき
export function closeSocketFromServer(socket: FakeWebSocket) {
  socket.readyState = CLOSED;
  socket.onclose?.(new CloseEvent("close"));
}
