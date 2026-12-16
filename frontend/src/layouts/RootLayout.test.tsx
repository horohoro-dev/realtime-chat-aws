import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { renderRoute } from "../test/renderRoute.tsx";
import { server } from "../test/server.ts";

describe("ログインの確認", () => {
  it("未ログイン（403）なら、今の URL を next に付けたログインの画面へのリンクを出す", async () => {
    server.use(http.get("/api/me/", () => new HttpResponse(null, { status: 403 })));

    renderRoute("/rooms/5?from=top#form");

    const link = await screen.findByRole("link", { name: "ログインする" });
    expect(link).toHaveAttribute(
      "href",
      `/api/login/?next=${encodeURIComponent("/rooms/5?from=top#form")}`,
    );
    expect(screen.getByRole("status")).toContainElement(link);
    expect(screen.queryByRole("heading", { level: 2 })).not.toBeInTheDocument();
  });

  it("ログイン済み（200）なら、表示名と画面を出す", async () => {
    server.use(
      http.get("/api/me/", () =>
        HttpResponse.json({ id: 1, public_id: "k3x9p2mq", display_name: "alice" }),
      ),
      http.get("/api/rooms/", () => HttpResponse.json([])),
    );

    renderRoute("/");

    expect(await screen.findByText("alice でログイン中")).toBeInTheDocument();
    expect(
      await screen.findByRole("heading", { level: 2, name: "まだルームがありません" }),
    ).toBeInTheDocument();
  });

  it("未ログインなら、ログアウトのボタンを出さない", async () => {
    server.use(http.get("/api/me/", () => new HttpResponse(null, { status: 403 })));

    renderRoute("/");

    await screen.findByRole("link", { name: "ログインする" });
    expect(screen.queryByRole("button", { name: "ログアウト" })).not.toBeInTheDocument();
  });

  it("403 以外の失敗なら、エラーの Alert を出す", async () => {
    server.use(http.get("/api/me/", () => new HttpResponse(null, { status: 500 })));

    renderRoute("/");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "利用者の情報を読み込めませんでした",
    );
  });
});
