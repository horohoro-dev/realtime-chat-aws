import { act, fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderRoute } from "../test/renderRoute.tsx";
import { server } from "../test/server.ts";

const alice = { id: 1, public_id: "k3x9p2mq", display_name: "alice" };
const chat = { id: 3, name: "雑談", created_by: alice, created_at: "2026-11-02T09:00:00Z" };
const dev = { id: 2, name: "開発の相談", created_by: alice, created_at: "2026-11-01T09:00:00Z" };
const rooms = [chat, dev];

beforeEach(() => {
  server.use(
    http.get("/api/me/", () => HttpResponse.json(alice)),
    http.get("/api/rooms/", () => HttpResponse.json(rooms)),
    http.get("/api/rooms/:roomId/", ({ params }) =>
      HttpResponse.json(rooms.find((room) => String(room.id) === params.roomId)),
    ),
    http.get("/api/rooms/:roomId/messages/", () => HttpResponse.json([])),
    http.get("/api/rooms/:roomId/members/", () =>
      HttpResponse.json([{ user: alice, joined_at: "2026-11-01T09:00:00Z" }]),
    ),
  );
});

afterEach(() => {
  localStorage.clear();
  Reflect.deleteProperty(navigator, "clipboard");
});

describe("/ を開いたとき", () => {
  it("最後に開いたルームが一覧にあれば、そのルームへ履歴を置き換えて移る", async () => {
    localStorage.setItem("rc:last-room:k3x9p2mq", "2");

    const { router } = renderRoute("/");

    expect(
      await screen.findByRole("heading", { level: 2, name: "開発の相談" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/2");
    expect(router.state.historyAction).toBe("REPLACE");
  });

  it("最後に開いたルームがなければ、一覧の先頭のルームへ移る", async () => {
    const { router } = renderRoute("/");

    expect(await screen.findByRole("heading", { level: 2, name: "雑談" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/3");
    expect(router.state.historyAction).toBe("REPLACE");
  });

  it("最後に開いたルームが一覧にない（もうメンバーでない）ときは、一覧の先頭のルームへ移る", async () => {
    localStorage.setItem("rc:last-room:k3x9p2mq", "99");

    const { router } = renderRoute("/");

    expect(await screen.findByRole("heading", { level: 2, name: "雑談" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/3");
  });

  it("最後に開いたルームから外された後に / へ戻ると、キャッシュの古い一覧ではなく取り直した一覧で移る", async () => {
    const { router } = renderRoute("/rooms/2");
    expect(
      await screen.findByRole("heading", { level: 2, name: "開発の相談" }),
    ).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "雑談" })).toBeInTheDocument();
    server.use(
      http.get("/api/rooms/", () => HttpResponse.json([chat])),
      http.get("/api/rooms/2/", () => new HttpResponse(null, { status: 404 })),
    );

    await act(() => router.navigate("/"));

    expect(await screen.findByRole("heading", { level: 2, name: "雑談" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/3");
  });

  it("ほかの利用者が最後に開いたルームは使わない", async () => {
    localStorage.setItem("rc:last-room:b7nw4hzr", "2");

    const { router } = renderRoute("/");

    expect(await screen.findByRole("heading", { level: 2, name: "雑談" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/3");
  });

  it("localStorage が例外を出すときは、一覧の先頭のルームへ移る", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });

    const { router } = renderRoute("/");

    expect(await screen.findByRole("heading", { level: 2, name: "雑談" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/3");
  });

  it("ルームが1つもないときは、/ のまま、案内と「新しいルーム」と自分のIDを出す", async () => {
    server.use(http.get("/api/rooms/", () => HttpResponse.json([])));

    const { router } = renderRoute("/");

    const guide = await screen.findByRole("region", { name: "まだルームがありません" });
    expect(within(guide).getByRole("link", { name: "新しいルーム" })).toHaveAttribute(
      "href",
      "/rooms/new",
    );
    expect(within(guide).getByText("k3x9p2mq")).toBeInTheDocument();
    expect(within(guide).getByRole("button", { name: "IDをコピー" })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "ルーム" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("ルームが1つもないとき、「IDをコピー」を押すと自分のIDをコピーする", async () => {
    server.use(http.get("/api/rooms/", () => HttpResponse.json([])));
    const writeText = vi.fn(() => Promise.resolve());
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });

    renderRoute("/");
    fireEvent.click(await screen.findByRole("button", { name: "IDをコピー" }));

    expect(await screen.findByText("コピーしました")).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledExactlyOnceWith("k3x9p2mq");
  });

  it("ルームの一覧を取れないときは、エラーの Alert を出す", async () => {
    server.use(http.get("/api/rooms/", () => new HttpResponse(null, { status: 403 })));

    renderRoute("/");

    const alerts = await screen.findAllByRole("alert");
    expect(alerts.some((alert) => alert.textContent?.includes("ページを再読み込み"))).toBe(true);
  });
});

describe("最後に開いたルームの保存", () => {
  it("チャットの画面でルームを開くと、利用者ごとのキーで localStorage に保存する", async () => {
    const { router } = renderRoute("/rooms/2");

    await vi.waitFor(() => {
      expect(localStorage.getItem("rc:last-room:k3x9p2mq")).toBe("2");
    });

    await router.navigate("/rooms/3");

    await vi.waitFor(() => {
      expect(localStorage.getItem("rc:last-room:k3x9p2mq")).toBe("3");
    });
  });

  it("見つからないルームは保存しない", async () => {
    server.use(
      http.get("/api/rooms/99/", () =>
        HttpResponse.json({ detail: "Not found." }, { status: 404 }),
      ),
    );

    renderRoute("/rooms/99");

    expect(
      await screen.findByRole("heading", { level: 2, name: "ルームが見つかりません" }),
    ).toBeInTheDocument();
    expect(localStorage.getItem("rc:last-room:k3x9p2mq")).toBeNull();
  });

  it("localStorage が例外を出しても、チャットの画面を出す", async () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("denied", "QuotaExceededError");
    });

    renderRoute("/rooms/3");

    expect(await screen.findByRole("heading", { level: 2, name: "雑談" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "メッセージ" })).toBeInTheDocument();
  });
});
