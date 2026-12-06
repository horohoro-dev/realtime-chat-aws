import { vi } from "vitest";

export type FakeWebSocket = {
  url: string;
  // 画面が送った JSON を読んだ値
  sent: unknown[];
  closedByClient: boolean;
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onclose: ((event: CloseEvent) => void) | null;
  send: (data: string) => void;
  close: () => void;
};

const created: { sockets: FakeWebSocket[] } = { sockets: [] };

function createFakeWebSocket(url: string): FakeWebSocket {
  const socket: FakeWebSocket = {
    url,
    sent: [],
    closedByClient: false,
    onopen: null,
    onmessage: null,
    onclose: null,
    send: (data) => {
      socket.sent = [...socket.sent, JSON.parse(data)];
    },
    close: () => {
      socket.closedByClient = true;
    },
  };
  created.sockets = [...created.sockets, socket];
  return socket;
}

// new WebSocket(url) で作られた偽の接続を、作られた順に記録する。
// 偽の接続は、テストが openSocket などを呼ぶまで何も起こさない
export function installFakeWebSocket() {
  created.sockets = [];
  vi.stubGlobal(
    "WebSocket",
    vi.fn(function constructFakeWebSocket(url: string) {
      return createFakeWebSocket(url);
    }),
  );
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
  socket.onopen?.(new Event("open"));
}

export function receiveOnSocket(socket: FakeWebSocket, data: unknown) {
  socket.onmessage?.(new MessageEvent("message", { data: JSON.stringify(data) }));
}

// サーバーが閉じたとき、つなぐのを拒んだとき
export function closeSocketFromServer(socket: FakeWebSocket) {
  socket.onclose?.(new CloseEvent("close"));
}
