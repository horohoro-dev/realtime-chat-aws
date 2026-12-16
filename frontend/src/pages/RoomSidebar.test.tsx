import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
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

async function openDrawer() {
  fireEvent.click(await screen.findByRole("button", { name: "ルームの一覧" }));
  return screen.findByRole("dialog", { name: "ルーム" });
}

// jsdom は CSS を当てないので、幅 1024px 未満で隠す lg:hidden に関係なくボタンを押せる
describe("上のバーから引き出すルームの一覧", () => {
  it("開くと、ルームの一覧と「新しいルーム」を出し、今のルームに印を付ける", async () => {
    renderRoute("/rooms/3");

    const drawer = await openDrawer();

    expect(within(drawer).getByRole("button", { name: "新しいルーム" })).toBeInTheDocument();
    expect(await within(drawer).findByRole("link", { name: "雑談" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(drawer).getByRole("link", { name: "開発の相談" })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("ルームを選ぶと、そのルームへ移って閉じる", async () => {
    const { router } = renderRoute("/rooms/3");

    const drawer = await openDrawer();
    fireEvent.click(await within(drawer).findByRole("link", { name: "開発の相談" }));

    expect(
      await screen.findByRole("heading", { level: 2, name: "開発の相談" }),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/2");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("「×」を押すと閉じ、開いたボタンにフォーカスを戻す", async () => {
    renderRoute("/rooms/3");
    const trigger = await screen.findByRole("button", { name: "ルームの一覧" });
    // fireEvent.click はフォーカスを移さないので、押す前にボタンへフォーカスを置く
    act(() => {
      trigger.focus();
    });

    const drawer = await openDrawer();
    fireEvent.click(within(drawer).getByRole("button", { name: "閉じる" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(trigger).toHaveFocus();
    });
  });

  it("「新しいルーム」で開いたダイアログを Esc で閉じると、引き出しは開いたままで、フォーカスを「新しいルーム」に戻す", async () => {
    renderRoute("/rooms/3");

    const drawer = await openDrawer();
    const newRoom = within(drawer).getByRole("button", { name: "新しいルーム" });
    act(() => {
      newRoom.focus();
    });
    fireEvent.click(newRoom);
    const dialog = await screen.findByRole("dialog", { name: "新しいルーム" });
    fireEvent.keyDown(dialog, { key: "Escape" });

    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: "新しいルーム" })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("dialog", { name: "ルーム" })).toBeInTheDocument();
    await waitFor(() => {
      expect(newRoom).toHaveFocus();
    });
  });

  it("「新しいルーム」から作ると、ダイアログと引き出しを閉じて作ったルームへ移り、フォーカスを開いたボタンに戻す", async () => {
    const created = {
      id: 7,
      name: "読書会",
      created_by: alice,
      created_at: "2026-11-03T09:00:00Z",
    };
    const receive = vi.fn();
    server.use(
      http.post("/api/rooms/", async ({ request }) => {
        receive(await request.json());
        return HttpResponse.json(created, { status: 201 });
      }),
      http.get("/api/rooms/7/", () => HttpResponse.json(created)),
    );
    const { router } = renderRoute("/rooms/3");
    const trigger = await screen.findByRole("button", { name: "ルームの一覧" });
    act(() => {
      trigger.focus();
    });

    const drawer = await openDrawer();
    fireEvent.click(within(drawer).getByRole("button", { name: "新しいルーム" }));
    const dialog = await screen.findByRole("dialog", { name: "新しいルーム" });
    fireEvent.change(within(dialog).getByRole("textbox", { name: "ルーム名" }), {
      target: { value: "読書会" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "ルームを作成" }));

    expect(await screen.findByRole("heading", { level: 2, name: "読書会" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/7");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(trigger).toHaveFocus();
    });
    expect(receive).toHaveBeenCalledExactlyOnceWith({ name: "読書会" });
  });

  it("上のバーのボタンは押すたびに開閉し、開いている間は aria-expanded を true にする", async () => {
    renderRoute("/rooms/3");
    const toggle = await screen.findByRole("button", { name: "ルームの一覧" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(toggle);
    const drawer = await screen.findByRole("dialog", { name: "ルーム" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(toggle).toHaveAttribute("aria-controls", drawer.id);

    fireEvent.click(toggle);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("開くと引き出しにフォーカスを移し、開いている間は上のバーを残して下の欄を操作できなくする", async () => {
    renderRoute("/rooms/3");
    await screen.findByRole("heading", { level: 2, name: "雑談" });

    const drawer = await openDrawer();

    expect(drawer).toHaveFocus();
    expect(screen.getByRole("main", { hidden: true })).toHaveAttribute("inert");
    expect(screen.getByRole("button", { name: "ログアウト" }).closest("[inert]")).toBeNull();

    fireEvent.click(within(drawer).getByRole("button", { name: "閉じる" }));
    await waitFor(() => {
      expect(screen.getByRole("main")).not.toHaveAttribute("inert");
    });
  });

  it("開いたままログインが切れると、引き出しを消し、下の欄を操作できるように戻す", async () => {
    const { queryClient } = renderRoute("/rooms/3");
    await openDrawer();

    server.use(
      http.get("/api/me/", () => HttpResponse.json({ detail: "forbidden" }, { status: 403 })),
    );
    await act(() => queryClient.invalidateQueries({ queryKey: ["me"] }));

    expect(await screen.findByRole("link", { name: "ログインする" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("main")).not.toHaveAttribute("inert");
  });

  it("Esc を押すと閉じる", async () => {
    renderRoute("/rooms/3");

    const drawer = await openDrawer();
    fireEvent.keyDown(drawer, { key: "Escape" });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("開いたまま幅が 1024px 以上になると閉じる", async () => {
    const listeners = new Set<(event: MediaQueryListEvent) => void>();
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: false,
      media: query,
      addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => {
        listeners.add(listener);
      },
      removeEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) => {
        listeners.delete(listener);
      },
    }));
    renderRoute("/rooms/3");
    await openDrawer();

    act(() => {
      [...listeners].forEach((listener) => {
        listener({ matches: true } as MediaQueryListEvent);
      });
    });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("チャットの見出しに、/ へ戻るリンクを出さない", async () => {
    renderRoute("/rooms/3");

    const room = await screen.findByRole("region", { name: "雑談" });

    expect(within(room).queryByRole("link", { name: "ルームの一覧" })).not.toBeInTheDocument();
  });
});
