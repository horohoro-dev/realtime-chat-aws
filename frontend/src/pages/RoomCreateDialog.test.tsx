import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderRoute } from "../test/renderRoute.tsx";
import { server } from "../test/server.ts";

const alice = { id: 1, public_id: "alice", display_name: "alice" };
const created = {
  id: 7,
  name: "読書会",
  created_by: alice,
  created_at: "2026-11-03T09:00:00Z",
};

beforeEach(() => {
  server.use(
    http.get("/api/me/", () => HttpResponse.json(alice)),
    http.get("/api/rooms/", () => HttpResponse.json([])),
    http.get("/api/rooms/7/", () => HttpResponse.json(created)),
    http.get("/api/rooms/7/messages/", () => HttpResponse.json([])),
    http.get("/api/rooms/7/members/", () =>
      HttpResponse.json([{ user: alice, joined_at: "2026-11-03T09:00:00Z" }]),
    ),
  );
});

// 作成を受け取ったら、作ったルームを返す
function serveCreated() {
  const receive = vi.fn();
  server.use(
    http.post("/api/rooms/", async ({ request }) => {
      receive(await request.json());
      return HttpResponse.json(created, { status: 201 });
    }),
  );
  return receive;
}

// 広い画面のサイドバーの「新しいルーム」。jsdom は CSS を当てないので、幅に関係なく押せる
async function sidebarButton() {
  const sidebar = await screen.findByRole("navigation", { name: "ルーム" });
  return within(sidebar).getByRole("button", { name: "新しいルーム" });
}

async function openDialog() {
  const button = await sidebarButton();
  // fireEvent.click はフォーカスを移さないので、押す前にボタンへフォーカスを置く
  act(() => {
    button.focus();
  });
  fireEvent.click(button);
  const dialog = await screen.findByRole("dialog", { name: "新しいルーム" });
  return { button, dialog };
}

async function submitName(name: string) {
  const input = await screen.findByRole("textbox", { name: "ルーム名" });
  fireEvent.change(input, { target: { value: name } });
  fireEvent.click(screen.getByRole("button", { name: "ルームを作成" }));
  return input;
}

describe("ルームを作るダイアログ", () => {
  it("サイドバーの「新しいルーム」で開き、作るとダイアログを閉じて作ったルームへ移る", async () => {
    const receive = serveCreated();
    const { router } = renderRoute("/");

    const { dialog } = await openDialog();
    await waitFor(() => {
      expect(within(dialog).getByRole("textbox", { name: "ルーム名" })).toHaveFocus();
    });
    expect(within(dialog).queryByRole("link", { name: "ルームの一覧" })).not.toBeInTheDocument();
    await submitName("読書会");

    expect(await screen.findByRole("heading", { level: 2, name: "読書会" })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/rooms/7");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(receive).toHaveBeenCalledExactlyOnceWith({ name: "読書会" });
  });

  it("ルームがないときの案内の「新しいルーム」からも作れる", async () => {
    const receive = serveCreated();
    const { router } = renderRoute("/");

    const guide = await screen.findByRole("region", { name: "まだルームがありません" });
    fireEvent.click(within(guide).getByRole("button", { name: "新しいルーム" }));
    await screen.findByRole("dialog", { name: "新しいルーム" });
    await submitName("読書会");

    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/rooms/7");
    });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(receive).toHaveBeenCalledExactlyOnceWith({ name: "読書会" });
  });

  it("名前が空なら、送らずに欄の下に誤りを出し、ダイアログを閉じない", async () => {
    const receive = serveCreated();
    renderRoute("/");

    const { dialog } = await openDialog();
    const input = await submitName("");

    await waitFor(() => {
      expect(input).toHaveAttribute("aria-invalid", "true");
    });
    expect(input).toHaveAccessibleDescription(expect.stringMatching(/.+/));
    expect(dialog).toBeInTheDocument();
    expect(receive).not.toHaveBeenCalled();
  });

  it("400 のときは、入力欄の下に name の項目の誤りを出し、ダイアログを閉じない", async () => {
    server.use(
      http.post("/api/rooms/", () =>
        HttpResponse.json({ name: ["この名前は使えません。"] }, { status: 400 }),
      ),
    );
    const { router } = renderRoute("/");

    const { dialog } = await openDialog();
    const input = await submitName("読書会");

    expect(await within(dialog).findByText("この名前は使えません。")).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription(expect.stringContaining("この名前は使えません。"));
    expect(dialog).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/");
  });

  it("長すぎる名前も切らずに送り、サーバーの誤りを入力欄の下に出して、ダイアログを閉じない", async () => {
    const receive = vi.fn();
    const longName = "あ".repeat(51);
    server.use(
      http.post("/api/rooms/", async ({ request }) => {
        receive(await request.json());
        return HttpResponse.json(
          { name: ["この項目が50文字より長くならないようにしてください。"] },
          { status: 400 },
        );
      }),
    );
    renderRoute("/");

    const { dialog } = await openDialog();
    const input = await submitName(longName);

    expect(input).not.toHaveAttribute("maxlength");
    expect(
      await within(dialog).findByText("この項目が50文字より長くならないようにしてください。"),
    ).toBeInTheDocument();
    expect(dialog).toBeInTheDocument();
    expect(receive).toHaveBeenCalledExactlyOnceWith({ name: longName });
  });

  it("Esc を押すと、作らずに閉じ、開いたボタンにフォーカスを戻す", async () => {
    const receive = serveCreated();
    const { router } = renderRoute("/");

    const { button, dialog } = await openDialog();
    fireEvent.change(within(dialog).getByRole("textbox", { name: "ルーム名" }), {
      target: { value: "読書会" },
    });
    fireEvent.keyDown(dialog, { key: "Escape" });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    await waitFor(() => {
      expect(button).toHaveFocus();
    });
    expect(receive).not.toHaveBeenCalled();
    expect(router.state.location.pathname).toBe("/");
  });

  it("ダイアログの外側を押すと、作らずに閉じる", async () => {
    const receive = serveCreated();
    const { router } = renderRoute("/");

    const { dialog } = await openDialog();
    fireEvent.change(within(dialog).getByRole("textbox", { name: "ルーム名" }), {
      target: { value: "読書会" },
    });
    const overlay = dialog.closest(".fixed");
    if (overlay === null) {
      throw new Error("ダイアログの外側がありません");
    }
    fireEvent.pointerDown(overlay, { button: 0 });
    fireEvent.click(overlay, { button: 0 });

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(receive).not.toHaveBeenCalled();
    expect(router.state.location.pathname).toBe("/");
  });

  it("「キャンセル」を押すと、作らずに閉じる", async () => {
    const receive = serveCreated();
    renderRoute("/");

    const { dialog } = await openDialog();
    fireEvent.click(within(dialog).getByRole("button", { name: "キャンセル" }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(receive).not.toHaveBeenCalled();
  });

  it("作成の途中は作成のボタンを押せず、もう一度送っても POST は1回", async () => {
    const receive = vi.fn();
    const postResponse: { resolve: () => void } = { resolve: () => undefined };
    const postResponded = new Promise<void>((resolve) => {
      postResponse.resolve = resolve;
    });
    server.use(
      http.post("/api/rooms/", async ({ request }) => {
        receive(await request.json());
        await postResponded;
        return new HttpResponse(null, { status: 500 });
      }),
    );
    renderRoute("/");

    await openDialog();
    const input = await submitName("読書会");
    await vi.waitFor(() => {
      expect(receive).toHaveBeenCalledOnce();
    });
    expect(screen.getByRole("button", { name: "ルームを作成" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    fireEvent.submit(input.closest("form") as HTMLFormElement);
    postResponse.resolve();

    await vi.waitFor(() => {
      expect(screen.getByRole("button", { name: "ルームを作成" })).not.toHaveAttribute(
        "aria-disabled",
      );
    });
    expect(receive).toHaveBeenCalledExactlyOnceWith({ name: "読書会" });
  });

  it("作成の状態が画面に届く前にもう一度送っても POST は1回", async () => {
    const receive = serveCreated();
    renderRoute("/");

    await openDialog();
    const input = await screen.findByRole("textbox", { name: "ルーム名" });
    fireEvent.change(input, { target: { value: "読書会" } });
    const form = input.closest("form") as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);

    expect(await screen.findByRole("heading", { level: 2, name: "読書会" })).toBeInTheDocument();
    expect(receive).toHaveBeenCalledExactlyOnceWith({ name: "読書会" });
  });

  it.each([
    ["400", () => HttpResponse.json({ name: ["この名前は使えません。"] }, { status: 400 })],
    ["500", () => new HttpResponse(null, { status: 500 })],
  ])("作成が %s で終わったあとは、もう一度送れる", async (_label, firstResponse) => {
    const receive = vi.fn();
    server.use(
      http.post("/api/rooms/", () => {
        receive();
        return firstResponse();
      }),
    );
    renderRoute("/");

    await openDialog();
    await submitName("読書会");
    await vi.waitFor(() => {
      expect(receive).toHaveBeenCalledOnce();
    });
    await vi.waitFor(() => {
      expect(screen.getByRole("button", { name: "ルームを作成" })).not.toHaveAttribute(
        "aria-disabled",
      );
    });
    await submitName("勉強会");

    await vi.waitFor(() => {
      expect(receive).toHaveBeenCalledTimes(2);
    });
  });

  it("作成の途中に名前を変えたら、送った名前への誤りは出さない", async () => {
    const receive = vi.fn();
    const postResponse: { resolve: () => void } = { resolve: () => undefined };
    const postResponded = new Promise<void>((resolve) => {
      postResponse.resolve = resolve;
    });
    server.use(
      http.post("/api/rooms/", async () => {
        receive();
        await postResponded;
        return HttpResponse.json({ name: ["この名前は使えません。"] }, { status: 400 });
      }),
    );
    renderRoute("/");

    await openDialog();
    const input = await submitName("読書会");
    await vi.waitFor(() => {
      expect(receive).toHaveBeenCalledOnce();
    });
    fireEvent.change(input, { target: { value: "勉強会" } });
    postResponse.resolve();

    await vi.waitFor(() => {
      expect(screen.getByRole("button", { name: "ルームを作成" })).not.toHaveAttribute(
        "aria-disabled",
      );
    });
    expect(screen.queryByText("この名前は使えません。")).not.toBeInTheDocument();
    expect(input).not.toHaveAttribute("aria-invalid");
  });

  it("400 以外の失敗なら、ダイアログを閉じずにエラーの Alert を出す", async () => {
    server.use(http.post("/api/rooms/", () => new HttpResponse(null, { status: 500 })));
    renderRoute("/");

    const { dialog } = await openDialog();
    await submitName("読書会");

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "ルームを作成できませんでした",
    );
    expect(within(dialog).getByRole("textbox", { name: "ルーム名" })).toHaveValue("読書会");
  });

  it.each([
    ["detail", { detail: "入力が正しくありません。" }],
    ["non_field_errors", { non_field_errors: ["入力が正しくありません。"] }],
  ])("name の誤りがない 400（%s）なら、エラーの Alert を出す", async (_label, body) => {
    server.use(http.post("/api/rooms/", () => HttpResponse.json(body, { status: 400 })));
    renderRoute("/");

    const { dialog } = await openDialog();
    const input = await submitName("読書会");

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "ルームを作成できませんでした",
    );
    expect(input).not.toHaveAttribute("aria-invalid");
  });

  it("セッションが切れて作成が 403 になったら、ログインの画面へのリンクを出す", async () => {
    const receiveMe = vi.fn();
    server.use(
      http.get("/api/me/", () => {
        receiveMe();
        return receiveMe.mock.calls.length === 1
          ? HttpResponse.json(alice)
          : new HttpResponse(null, { status: 403 });
      }),
      http.post("/api/rooms/", () => new HttpResponse(null, { status: 403 })),
    );
    renderRoute("/");

    await openDialog();
    await submitName("読書会");

    expect(await screen.findByRole("link", { name: "ログインする" })).toHaveAttribute(
      "href",
      `/api/login/?next=${encodeURIComponent("/")}`,
    );
    expect(screen.queryByRole("textbox", { name: "ルーム名" })).not.toBeInTheDocument();
    expect(receiveMe).toHaveBeenCalledTimes(2);
  });

  it("/rooms/new を開くと / に置き換えて移る", async () => {
    const { router } = renderRoute("/rooms/new");

    await vi.waitFor(() => {
      expect(router.state.location.pathname).toBe("/");
    });
    expect(router.state.historyAction).toBe("REPLACE");
  });
});
