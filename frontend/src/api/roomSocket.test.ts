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
  sender: { id: 1, username: "alice" },
  body: "おはようございます",
  created_at: "2026-11-03T09:00:00Z",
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
  it("message の種類からメッセージを取り出し、pong と読めないものは無視する", () => {
    expect(parseRoomEvent(JSON.stringify({ type: "message", message }))).toEqual(message);
    expect(parseRoomEvent(JSON.stringify({ type: "pong" }))).toBeUndefined();
    expect(parseRoomEvent(JSON.stringify({ type: "message", message: { id: 1 } }))).toBeUndefined();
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
    const close = openRoomSocket(roomId, { onOpen, onMessage });
    return { onOpen, onMessage, close };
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

  it("サーバーが閉じたら ping をやめ、1秒後に新しくつなぐ", () => {
    const { onOpen } = open();
    const first = latestSocket();
    openSocket(first);

    closeSocketFromServer(first);
    vi.advanceTimersByTime(60_000 - 1000);
    expect(first.sent).toEqual([]);
    expect(fakeSockets()).toHaveLength(2);

    openSocket(latestSocket());
    expect(onOpen).toHaveBeenCalledTimes(2);
  });

  it("つなぐのを拒まれ続けたら、待ち時間を1秒から倍に伸ばし、30秒で止める", () => {
    open();
    const waits = [1000, 2000, 4000, 8000, 16_000, 30_000, 30_000];

    waits.forEach((wait, index) => {
      closeSocketFromServer(latestSocket());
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

  it("返した関数で、接続を閉じ、ping と再接続をやめる", () => {
    const { close } = open();
    const socket = latestSocket();
    openSocket(socket);

    close();
    expect(socket.closedByClient).toBe(true);
    closeSocketFromServer(socket);
    vi.advanceTimersByTime(120_000);
    expect(socket.sent).toEqual([]);
    expect(fakeSockets()).toHaveLength(1);
  });

  it("再接続を待っている間に返した関数を呼んだら、つながない", () => {
    const { close } = open();
    closeSocketFromServer(latestSocket());

    close();
    vi.advanceTimersByTime(120_000);
    expect(fakeSockets()).toHaveLength(1);
  });
});
