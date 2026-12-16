import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { meKeys } from "../api/queries/me.ts";
import { renderRoute } from "../test/renderRoute.tsx";
import { server } from "../test/server.ts";

const newcomer = { id: 3, public_id: "k3x9p2mq", display_name: null };
const bob = { id: 3, public_id: "k3x9p2mq", display_name: "bob" };
const room = { id: 5, name: "読書会", created_by: bob, created_at: "2026-11-03T09:00:00Z" };

function serveRoom() {
  server.use(
    http.get("/api/rooms/", () => HttpResponse.json([room])),
    http.get("/api/rooms/5/", () => HttpResponse.json(room)),
    http.get("/api/rooms/5/messages/", () => HttpResponse.json([])),
    http.get("/api/rooms/5/members/", () =>
      HttpResponse.json([{ user: bob, joined_at: "2026-11-03T09:00:00Z" }]),
    ),
  );
}

async function submitDisplayName(displayName: string) {
  const input = await screen.findByRole("textbox", { name: "表示名" });
  fireEvent.change(input, { target: { value: displayName } });
  fireEvent.click(screen.getByRole("button", { name: "決める" }));
  return input;
}

// resolve を呼ぶまで返らない promise。API の応答の順番を決めるのに使う
function gate() {
  const handle: { resolve?: () => void } = {};
  const promise = new Promise<void>((resolve) => {
    handle.resolve = resolve;
  });
  return { promise, resolve: () => handle.resolve?.() };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("表示名を決める", () => {
  it("表示名が null なら、元の画面の代わりに表示名を決める画面を出し、IDは自動で決まることを伝える", async () => {
    server.use(http.get("/api/me/", () => HttpResponse.json(newcomer)));

    renderRoute("/rooms/5");

    expect(
      await screen.findByRole("heading", { level: 2, name: "表示名を決めてください" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        /IDは自動で決まります。右上の自分の名前から開くプロフィールで確かめられます/,
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/でログイン中/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "ログアウト" })).toBeInTheDocument();
  });

  it("決めたら、PATCH で表示名を送り、/ の画面に進む", async () => {
    const receive = vi.fn();
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.get("/api/rooms/", () => HttpResponse.json([])),
      http.patch("/api/me/", async ({ request }) => {
        receive(await request.json());
        return HttpResponse.json({ id: 3, public_id: "k3x9p2mq", display_name: "山田" });
      }),
    );

    renderRoute("/");
    await submitDisplayName("山田");

    expect(
      await screen.findByRole("heading", { level: 2, name: "まだルームがありません" }),
    ).toBeInTheDocument();
    expect(screen.getByText("山田 でログイン中")).toBeInTheDocument();
    expect(receive).toHaveBeenCalledExactlyOnceWith({ display_name: "山田" });
  });

  it("決めたら、表示名を出して元の画面に戻る", async () => {
    const receive = vi.fn();
    serveRoom();
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.patch("/api/me/", async ({ request }) => {
        receive(await request.json());
        return HttpResponse.json({ id: 3, public_id: "k3x9p2mq", display_name: "bob" });
      }),
    );

    renderRoute("/rooms/5");
    await submitDisplayName("bob");

    expect(await screen.findByRole("heading", { level: 2, name: "読書会" })).toBeInTheDocument();
    expect(screen.getByText("bob でログイン中")).toBeInTheDocument();
    expect(receive).toHaveBeenCalledExactlyOnceWith({ display_name: "bob" });
  });

  it("保存の前に始まった利用者の取得が後で返っても、決めた表示名を残す", async () => {
    const staleMeRequest = vi.fn();
    const { promise: staleMeGate, resolve: releaseStaleMe } = gate();
    serveRoom();
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer), { once: true }),
      http.get("/api/me/", async () => {
        staleMeRequest();
        await staleMeGate;
        return HttpResponse.json(newcomer);
      }),
      http.patch("/api/me/", () =>
        HttpResponse.json({ id: 3, public_id: "k3x9p2mq", display_name: "bob" }),
      ),
    );

    const { queryClient } = renderRoute("/rooms/5");
    await screen.findByRole("textbox", { name: "表示名" });
    void queryClient.refetchQueries({ queryKey: meKeys.all });
    await vi.waitFor(() => {
      expect(staleMeRequest).toHaveBeenCalledOnce();
    });
    await submitDisplayName("bob");
    expect(await screen.findByText("bob でログイン中")).toBeInTheDocument();
    releaseStaleMe();

    // 古い取得がキャッシュに書かれるなら、書き終えるまで fetching が続く
    await vi.waitFor(() => {
      expect(queryClient.isFetching({ queryKey: meKeys.all })).toBe(0);
    });
    expect(queryClient.getQueryData(meKeys.all)).toEqual({
      id: 3,
      public_id: "k3x9p2mq",
      display_name: "bob",
    });
    expect(screen.getByText("bob でログイン中")).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 2, name: "読書会" })).toBeInTheDocument();
  });

  it("400 のときは、入力欄の下に display_name の項目の誤りを出す", async () => {
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.patch("/api/me/", () =>
        HttpResponse.json({ display_name: ["改行や制御文字は使えません。"] }, { status: 400 }),
      ),
    );

    renderRoute("/");
    const input = await submitDisplayName("alice");

    expect(await screen.findByText("改行や制御文字は使えません。")).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("表示名を決めてください");
  });

  it("400 以外の失敗なら、エラーの Alert を出し、入力した名前を残す", async () => {
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.patch("/api/me/", () => new HttpResponse(null, { status: 500 })),
    );

    renderRoute("/");
    const input = await submitDisplayName("bob");

    expect(await screen.findByRole("alert")).toHaveTextContent("表示名を保存できませんでした");
    expect(input).toHaveValue("bob");
  });
});

describe("ログアウト", () => {
  it("ログアウトの API が返した URL に移る", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    server.use(
      http.get("/api/me/", () =>
        HttpResponse.json({ id: 1, public_id: "alice", display_name: "alice" }),
      ),
      http.get("/api/rooms/", () => HttpResponse.json([])),
      http.post("/api/logout/", () =>
        HttpResponse.json({ next_url: "https://auth.example.com/logout?client_id=x" }),
      ),
    );

    renderRoute("/");
    fireEvent.click(await screen.findByRole("button", { name: "ログアウト" }));

    await vi.waitFor(() => {
      expect(assign).toHaveBeenCalledExactlyOnceWith("https://auth.example.com/logout?client_id=x");
    });
  });

  it("応答の前にログアウトのボタンが消えても、返った URL に移る", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    const { promise: logoutGate, resolve: releaseLogout } = gate();
    server.use(
      http.get("/api/me/", () =>
        HttpResponse.json({ id: 1, public_id: "alice", display_name: "alice" }),
      ),
      http.get("/api/rooms/", () => HttpResponse.json([])),
      http.post("/api/logout/", async () => {
        await logoutGate;
        return HttpResponse.json({ next_url: "https://auth.example.com/logout?client_id=x" });
      }),
    );

    const { queryClient } = renderRoute("/");
    fireEvent.click(await screen.findByRole("button", { name: "ログアウト" }));
    queryClient.setQueryData(meKeys.all, null);
    await vi.waitFor(() => {
      expect(screen.queryByRole("button", { name: "ログアウト" })).not.toBeInTheDocument();
    });
    releaseLogout();

    await vi.waitFor(() => {
      expect(assign).toHaveBeenCalledExactlyOnceWith("https://auth.example.com/logout?client_id=x");
    });
  });

  it("失敗したら、そのことを出す", async () => {
    server.use(
      http.get("/api/me/", () =>
        HttpResponse.json({ id: 1, public_id: "alice", display_name: "alice" }),
      ),
      http.get("/api/rooms/", () => HttpResponse.json([])),
      http.post("/api/logout/", () => new HttpResponse(null, { status: 500 })),
    );

    renderRoute("/");
    fireEvent.click(await screen.findByRole("button", { name: "ログアウト" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("ログアウトできませんでした");
  });
});
