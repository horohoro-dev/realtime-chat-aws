import { fireEvent, screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderRoute } from "../test/renderRoute.tsx";
import { server } from "../test/server.ts";

const newcomer = { id: 3, username: null };

async function submitUsername(username: string) {
  const input = await screen.findByRole("textbox", { name: "利用者名" });
  fireEvent.change(input, { target: { value: username } });
  fireEvent.click(screen.getByRole("button", { name: "決める" }));
  return input;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("利用者名を決める", () => {
  it("利用者名が決まっていなければ、元の画面の代わりに利用者名を決める画面を出す", async () => {
    server.use(http.get("/api/me/", () => HttpResponse.json(newcomer)));

    renderRoute("/rooms/new");

    expect(
      await screen.findByRole("heading", { level: 2, name: "利用者名を決める" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/でログイン中/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "ログアウト" })).toBeInTheDocument();
  });

  it("決めたら、利用者名を出して元の画面に戻る", async () => {
    const receive = vi.fn();
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.post("/api/me/username/", async ({ request }) => {
        receive(await request.json());
        return HttpResponse.json({ id: 3, username: "bob" });
      }),
    );

    renderRoute("/rooms/new");
    await submitUsername("bob");

    expect(
      await screen.findByRole("heading", { level: 2, name: "新しいルーム" }),
    ).toBeInTheDocument();
    expect(screen.getByText("bob でログイン中")).toBeInTheDocument();
    expect(receive).toHaveBeenCalledExactlyOnceWith({ username: "bob" });
  });

  it("400 のときは、入力欄の下に username の項目の誤りを出す", async () => {
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.post("/api/me/username/", () =>
        HttpResponse.json(
          { username: ["この利用者名はほかの人が使っています。"] },
          { status: 400 },
        ),
      ),
    );

    renderRoute("/");
    const input = await submitUsername("alice");

    expect(await screen.findByText("この利用者名はほかの人が使っています。")).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("利用者名を決める");
  });

  it("400 以外の失敗なら、エラーの Alert を出し、入力した名前を残す", async () => {
    server.use(
      http.get("/api/me/", () => HttpResponse.json(newcomer)),
      http.post("/api/me/username/", () => new HttpResponse(null, { status: 500 })),
    );

    renderRoute("/");
    const input = await submitUsername("bob");

    expect(await screen.findByRole("alert")).toHaveTextContent("利用者名を保存できませんでした");
    expect(input).toHaveValue("bob");
  });
});

describe("ログアウト", () => {
  it("ログアウトの API が返した URL に移る", async () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    server.use(
      http.get("/api/me/", () => HttpResponse.json({ id: 1, username: "alice" })),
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

  it("失敗したら、そのことを出す", async () => {
    server.use(
      http.get("/api/me/", () => HttpResponse.json({ id: 1, username: "alice" })),
      http.get("/api/rooms/", () => HttpResponse.json([])),
      http.post("/api/logout/", () => new HttpResponse(null, { status: 500 })),
    );

    renderRoute("/");
    fireEvent.click(await screen.findByRole("button", { name: "ログアウト" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("ログアウトできませんでした");
  });
});
