import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  closeSocketFromServer,
  fakeSockets,
  latestSocket,
  openSocket,
  receiveOnSocket,
} from "../test/fakeWebSocket.ts";
import { openRoomSocket, parseRoomEvent, reconnectDelay, roomSocketUrl } from "./roomSocket.ts";

const message = {
  id: 10,
  sender: { id: 1, public_id: "alice", display_name: "alice" },
  body: "おはようございます",
  created_at: "2026-11-03T09:00:00Z",
  attachments: [],
};

function pingsSent() {
  return latestSocket().sent.filter((data) => JSON.stringify(data) === '{"type":"ping"}').length;
}

describe("roomSocketUrl", () => {
  it("http の画面からは ws で、https の画面からは wss で、同じホストにつなぐ", () => {
    expect(roomSocketUrl(3, { protocol: "http:", host: "localhost:4173" })).toBe(
      "ws://localhost:4173/ws/rooms/3/",
    );
    expect(roomSocketUrl(3, { protocol: "https:", host: "chat.example.com" })).toBe(
      "wss://chat.example.com/ws/rooms/3/",
    );
  });
});

describe("parseRoomEvent", () => {
  it("message と message.updated の種類からメッセージを取り出し、pong と読めないものは無視する", () => {
    expect(parseRoomEvent(JSON.stringify({ type: "message", message }))).toEqual({
      type: "message",
      message,
    });
    expect(parseRoomEvent(JSON.stringify({ type: "message.updated", message }))).toEqual({
      type: "message.updated",
      message,
    });
    expect(parseRoomEvent(JSON.stringify({ type: "other", message }))).toBeUndefined();
    expect(parseRoomEvent(JSON.stringify({ type: "pong" }))).toBeUndefined();
    expect(parseRoomEvent(JSON.stringify({ type: "message", message: { id: 1 } }))).toBeUndefined();
    expect(
      parseRoomEvent(
        JSON.stringify({
          type: "message",
          message: { ...message, sender: { id: 1, username: "a" } },
        }),
      ),
    ).toBeUndefined();
    expect(parseRoomEvent("{")).toBeUndefined();
  });
});

describe("reconnectDelay", () => {
  it("1秒から倍に伸ばし、30秒で止める", () => {
    expect([0, 1, 2, 3, 4, 5, 6].map(reconnectDelay)).toEqual([
      1000, 2000, 4000, 8000, 16_000, 30_000, 30_000,
    ]);
  });
});

describe("openRoomSocket", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  function open(roomId = 3) {
    const onOpen = vi.fn();
    const onMessage = vi.fn();
    const onMessageUpdated = vi.fn();
    const onClose = vi.fn();
    const close = openRoomSocket(roomId, { onOpen, onMessage, onMessageUpdated, onClose });
    return { onOpen, onMessage, onMessageUpdated, onClose, close };
  }

  it("ルームの URL につなぎ、つながったら onOpen を呼ぶ", () => {
    const { onOpen } = open();

    expect(fakeSockets()).toHaveLength(1);
    expect(latestSocket().url).toBe("ws://localhost:3000/ws/rooms/3/");
    expect(onOpen).not.toHaveBeenCalled();
    openSocket(latestSocket());
    expect(onOpen).toHaveBeenCalledOnce();
  });

  it("届いたメッセージを onMessage に渡し、pong は渡さない", () => {
    const { onMessage } = open();
    openSocket(latestSocket());

    receiveOnSocket(latestSocket(), { type: "pong" });
    receiveOnSocket(latestSocket(), { type: "message", message });

    expect(onMessage).toHaveBeenCalledExactlyOnceWith(message);
  });

  it("message.updated で届いたメッセージは onMessageUpdated に渡す", () => {
    const { onMessage, onMessageUpdated } = open();
    openSocket(latestSocket());

    receiveOnSocket(latestSocket(), { type: "message.updated", message });

    expect(onMessageUpdated).toHaveBeenCalledExactlyOnceWith(message);
    expect(onMessage).not.toHaveBeenCalled();
  });

  it("つながっている間、30秒ごとに ping を送る", () => {
    open();
    openSocket(latestSocket());

    vi.advanceTimersByTime(29_999);
    expect(pingsSent()).toBe(0);
    vi.advanceTimersByTime(1);
    expect(pingsSent()).toBe(1);
    vi.advanceTimersByTime(30_000);
    expect(pingsSent()).toBe(2);
  });

  it("サーバーが閉じたら onClose を呼んで ping をやめ、1秒後に新しくつなぐ", () => {
    const { onOpen, onClose } = open();
    const first = latestSocket();
    openSocket(first);

    closeSocketFromServer(first);
    expect(onClose).toHaveBeenCalledOnce();
    vi.advanceTimersByTime(60_000 - 1000);
    expect(first.sent).toEqual([]);
    expect(fakeSockets()).toHaveLength(2);

    openSocket(latestSocket());
    expect(onOpen).toHaveBeenCalledTimes(2);
  });

  it("つなぐのを拒まれ続けたら、そのたびに onClose を呼び、待ち時間を1秒から倍に伸ばし、30秒で止める", () => {
    const { onClose } = open();
    const waits = [1000, 2000, 4000, 8000, 16_000, 30_000, 30_000];

    waits.forEach((wait, index) => {
      closeSocketFromServer(latestSocket());
      expect(onClose).toHaveBeenCalledTimes(index + 1);
      vi.advanceTimersByTime(wait - 1);
      expect(fakeSockets()).toHaveLength(index + 1);
      vi.advanceTimersByTime(1);
      expect(fakeSockets()).toHaveLength(index + 2);
    });
  });

  it("つながったら、次に切れたときの待ち時間を1秒に戻す", () => {
    open();
    closeSocketFromServer(latestSocket());
    vi.advanceTimersByTime(1000);
    closeSocketFromServer(latestSocket());
    vi.advanceTimersByTime(2000);
    expect(fakeSockets()).toHaveLength(3);

    openSocket(latestSocket());
    closeSocketFromServer(latestSocket());
    vi.advanceTimersByTime(1000);
    expect(fakeSockets()).toHaveLength(4);
  });

  it("返した関数で、接続を閉じ、ping と再接続をやめ、onClose を呼ばない", () => {
    const { close, onClose } = open();
    const socket = latestSocket();
    openSocket(socket);

    close();
    expect(socket.closedByClient).toBe(true);
    closeSocketFromServer(socket);
    vi.advanceTimersByTime(120_000);
    expect(socket.sent).toEqual([]);
    expect(fakeSockets()).toHaveLength(1);
    expect(onClose).not.toHaveBeenCalled();
  });

  it("つながる前に返した関数を呼んだら、つながってから閉じ、onOpen と onMessage を呼ばない", () => {
    const { close, onOpen, onMessage } = open();
    const socket = latestSocket();

    close();
    expect(socket.closedByClient).toBe(false);
    openSocket(socket);
    receiveOnSocket(socket, { type: "message", message });

    expect(socket.closedByClient).toBe(true);
    expect(onOpen).not.toHaveBeenCalled();
    expect(onMessage).not.toHaveBeenCalled();
  });

  it("再接続を待っている間に返した関数を呼んだら、つながない", () => {
    const { close } = open();
    closeSocketFromServer(latestSocket());

    close();
    vi.advanceTimersByTime(120_000);
    expect(fakeSockets()).toHaveLength(1);
  });
});
