import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderRoute } from "../test/renderRoute.tsx";
import { S3_UPLOAD_URL, serveS3Upload } from "../test/s3.ts";
import { server } from "../test/server.ts";

const MB = 1024 * 1024;
const NEW_AVATAR_URL = "https://bucket.example/avatars/1/av-1.webp";

const alice = {
  id: 1,
  public_id: "k3x9p2mq",
  display_name: "alice",
  attachments_enabled: true,
  avatar_url: null,
  avatar_enabled: true,
};

function fakeFile(name: string, type: string, size: number) {
  const file = new File(["abc"], name, { type });
  if (size !== 3) {
    Object.defineProperty(file, "size", { value: size });
  }
  return file;
}

function fileInput(): HTMLInputElement {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]');
  if (input === null) {
    throw new Error("ファイルを選ぶ input がありません");
  }
  return input;
}

async function chooseAvatar(file: File) {
  await screen.findByRole("button", { name: "画像を変える" });
  fireEvent.change(fileInput(), { target: { files: [file] } });
}

function avatarRegion() {
  return screen.getByRole("region", { name: "画像" });
}

function profileLink() {
  return screen.getByRole("link", { name: /^プロフィール/ });
}

function imageSrc(element: HTMLElement) {
  return element.querySelector("img")?.getAttribute("src") ?? null;
}

function stubClipboard(writeText: (text: string) => Promise<void>) {
  const clipboard = { writeText: vi.fn(writeText) };
  Object.defineProperty(navigator, "clipboard", { value: clipboard, configurable: true });
  return clipboard.writeText;
}

// 画像の変更を始める API と S3 を用意する。complete は完了の API への呼び出しごとに応答を返す
function serveAvatarChange(complete: (call: number) => Response | Promise<Response>) {
  const received = { start: vi.fn(), complete: vi.fn() };
  serveS3Upload(() => 204);
  server.use(
    http.post("/api/me/avatar/", async ({ request }) => {
      received.start(await request.json());
      return HttpResponse.json(
        { id: "av-1", upload: { url: S3_UPLOAD_URL, fields: { key: "avatar-uploads/1/av-1" } } },
        { status: 201 },
      );
    }),
    http.post("/api/me/avatar/av-1/complete/", async ({ request }) => {
      received.complete(await request.json());
      return complete(received.complete.mock.calls.length);
    }),
  );
  return received;
}

beforeEach(() => {
  server.use(
    http.get("/api/me/", () => HttpResponse.json(alice)),
    http.get("/api/rooms/", () => HttpResponse.json([])),
  );
});

afterEach(() => {
  vi.useRealTimers();
  Reflect.deleteProperty(navigator, "clipboard");
});

describe("プロフィールの画面", () => {
  it("上の帯の自分の紋と表示名から開ける", async () => {
    renderRoute("/");

    fireEvent.click(
      await screen.findByRole("link", { name: "プロフィール（alice でログイン中）" }),
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "プロフィール" }),
    ).toBeInTheDocument();
  });
});

describe("表示名", () => {
  it("保存すると PATCH で表示名を送り、上の帯の名前が変わる", async () => {
    const receive = vi.fn();
    server.use(
      http.patch("/api/me/", async ({ request }) => {
        receive(await request.json());
        return HttpResponse.json({ ...alice, display_name: "山田" });
      }),
    );

    renderRoute("/profile");
    const input = await screen.findByRole("textbox", { name: "表示名" });
    expect(input).toHaveValue("alice");
    fireEvent.change(input, { target: { value: "山田" } });
    fireEvent.click(screen.getByRole("button", { name: "保存する" }));

    expect(await screen.findByText("山田 でログイン中")).toBeInTheDocument();
    expect(screen.getByText("表示名を保存しました。")).toBeInTheDocument();
    expect(receive).toHaveBeenCalledExactlyOnceWith({ display_name: "山田" });
  });

  it("400 のときは、入力欄の下に display_name の項目の誤りを出す", async () => {
    server.use(
      http.patch("/api/me/", () =>
        HttpResponse.json({ display_name: ["改行や制御文字は使えません。"] }, { status: 400 }),
      ),
    );

    renderRoute("/profile");
    const input = await screen.findByRole("textbox", { name: "表示名" });
    fireEvent.change(input, { target: { value: "a\tb" } });
    fireEvent.click(screen.getByRole("button", { name: "保存する" }));

    expect(await screen.findByText("改行や制御文字は使えません。")).toBeInTheDocument();
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText("alice でログイン中")).toBeInTheDocument();
  });

  it("編集していない間は、取り直した自分の情報の表示名を入力欄に出す", async () => {
    const { queryClient } = renderRoute("/profile");
    const input = await screen.findByRole("textbox", { name: "表示名" });
    expect(input).toHaveValue("alice");

    server.use(http.get("/api/me/", () => HttpResponse.json({ ...alice, display_name: "bob" })));
    await queryClient.refetchQueries();

    expect(await screen.findByText("bob でログイン中")).toBeInTheDocument();
    expect(input).toHaveValue("bob");
  });
});

describe("ID", () => {
  it("ID を等幅で出し、コピーのボタンで navigator.clipboard.writeText に渡して「コピーしました」を2秒出す", async () => {
    const writeText = stubClipboard(() => Promise.resolve());

    renderRoute("/profile");
    expect(await screen.findByText("k3x9p2mq", { selector: "code" })).toBeInTheDocument();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fireEvent.click(screen.getByRole("button", { name: "IDをコピー" }));

    expect(await screen.findByText("コピーしました")).toBeInTheDocument();
    expect(writeText).toHaveBeenCalledExactlyOnceWith("k3x9p2mq");

    await vi.advanceTimersByTimeAsync(1_000);
    expect(screen.getByText("コピーしました")).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(1_000);
    await vi.waitFor(() => {
      expect(screen.queryByText("コピーしました")).not.toBeInTheDocument();
    });
  });

  it("画面を離れたら、「コピーしました」を消すタイマーを残さない", async () => {
    stubClipboard(() => Promise.resolve());

    const { unmount } = renderRoute("/profile");
    const copyButton = await screen.findByRole("button", { name: "IDをコピー" });
    const schedule = vi.spyOn(globalThis, "setTimeout");
    fireEvent.click(copyButton);
    expect(await screen.findByText("コピーしました")).toBeInTheDocument();
    const resetIndex = schedule.mock.calls.findIndex(([, ms]) => ms === 2_000);
    const resetTimer = schedule.mock.results[resetIndex]?.value;
    const clear = vi.spyOn(globalThis, "clearTimeout");
    unmount();

    expect(resetTimer).toBeDefined();
    expect(clear).toHaveBeenCalledWith(resetTimer);
  });

  it("コピーできなければ、ID を選んでコピーするよう伝える", async () => {
    stubClipboard(() => Promise.reject(new Error("NotAllowedError")));

    renderRoute("/profile");
    fireEvent.click(await screen.findByRole("button", { name: "IDをコピー" }));

    expect(
      await screen.findByText("コピーできませんでした。IDを選んでコピーしてください"),
    ).toBeInTheDocument();
  });
});

describe("画像", () => {
  it("avatar_enabled が false なら、画像を変える・外すボタンを出さない", async () => {
    server.use(
      http.get("/api/me/", () =>
        HttpResponse.json({ ...alice, avatar_enabled: false, avatar_url: NEW_AVATAR_URL }),
      ),
    );

    renderRoute("/profile");

    expect(
      await screen.findByRole("heading", { level: 2, name: "プロフィール" }),
    ).toBeInTheDocument();
    expect(imageSrc(avatarRegion())).toBe(NEW_AVATAR_URL);
    expect(screen.queryByRole("button", { name: "画像を変える" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "画像を外す" })).not.toBeInTheDocument();
  });

  it("画像がなければ、画像を外すボタンを出さない", async () => {
    renderRoute("/profile");

    expect(await screen.findByRole("button", { name: "画像を変える" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "画像を外す" })).not.toBeInTheDocument();
  });

  it("変えると、202 の間は2秒ごとに完了の API を呼び直し、200 の ready で画面と上の帯の画像を替える", async () => {
    const uploaded = vi.fn();
    const received = serveAvatarChange((call) =>
      call === 1
        ? HttpResponse.json({ status: "scanning" }, { status: 202 })
        : HttpResponse.json({ status: "ready", me: { ...alice, avatar_url: NEW_AVATAR_URL } }),
    );
    serveS3Upload((form) => {
      uploaded([...form.keys()]);
      return 204;
    });

    renderRoute("/profile");
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await chooseAvatar(fakeFile("face.png", "image/png", 2 * MB));

    expect(await screen.findByText("画像を変えています…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "画像を変える" })).toBeDisabled();
    await vi.waitFor(() => {
      expect(received.complete).toHaveBeenCalledOnce();
    });
    expect(imageSrc(avatarRegion())).toBeNull();
    await vi.advanceTimersByTimeAsync(2_000);

    expect(await screen.findByText("画像を変えました。")).toBeInTheDocument();
    expect(imageSrc(avatarRegion())).toBe(NEW_AVATAR_URL);
    expect(imageSrc(profileLink())).toBe(NEW_AVATAR_URL);
    expect(received.start).toHaveBeenCalledExactlyOnceWith({
      content_type: "image/png",
      size: 2 * MB,
    });
    expect(received.complete.mock.calls).toEqual([[{ uploaded: true }], [{ uploaded: true }]]);
    expect(uploaded).toHaveBeenCalledExactlyOnceWith(["key", "file"]);
    expect(screen.getByRole("button", { name: "画像を外す" })).toBeEnabled();
  });

  it.each(["failed", "infected"])(
    "完了の API が %s を返したら、Alert で別の画像を選ぶよう伝える",
    async (status) => {
      serveAvatarChange(() => HttpResponse.json({ status }));

      renderRoute("/profile");
      await chooseAvatar(fakeFile("face.png", "image/png", 3));

      expect(await screen.findByRole("alert")).toHaveTextContent(
        "画像を変えられませんでした。別の画像を選んでください。",
      );
      expect(imageSrc(avatarRegion())).toBeNull();
      expect(screen.getByRole("button", { name: "画像を変える" })).toBeEnabled();
    },
  );

  it("S3 に送れなければ、完了の API に uploaded: false を知らせ、時間をおいて試すよう伝える", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const received = serveAvatarChange(() => HttpResponse.json({ status: "failed" }));
    serveS3Upload(() => 403);

    renderRoute("/profile");
    await chooseAvatar(fakeFile("face.png", "image/png", 3));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("画像を送れませんでした。時間をおいてもう一度試してください。");
    expect(alert).not.toHaveTextContent("別の画像を選んでください");
    expect(received.complete).toHaveBeenCalledExactlyOnceWith({ uploaded: false });
  });

  it("2分たっても 202 のままなら、呼び直すのをやめて、時間をおいて試すよう伝える", async () => {
    const received = serveAvatarChange(() =>
      HttpResponse.json({ status: "processing" }, { status: 202 }),
    );

    renderRoute("/profile");
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await chooseAvatar(fakeFile("face.png", "image/png", 3));
    await vi.waitFor(() => {
      expect(received.complete).toHaveBeenCalledOnce();
    });
    vi.setSystemTime(Date.now() + 2 * 60_000);
    await vi.advanceTimersByTimeAsync(2_000);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "画像の確認に時間がかかっています。時間をおいてもう一度試してください。",
    );
    expect(received.complete).toHaveBeenCalledTimes(2);
  });

  it("決まりに合わないファイルは、API に送らずに理由を出す", async () => {
    const received = serveAvatarChange(() => HttpResponse.json({ status: "ready" }));

    renderRoute("/profile");
    await chooseAvatar(fakeFile("memo.txt", "text/plain", 3));
    expect(await screen.findByRole("alert")).toHaveTextContent("この種類のファイルは使えません");

    fireEvent.change(fileInput(), {
      target: { files: [fakeFile("big.png", "image/png", 5 * MB + 1)] },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("画像は5 MBまでです");
    expect(received.start).not.toHaveBeenCalled();
  });

  it("1時間の回数の上限を超えたら、そのことを出す", async () => {
    server.use(
      http.post("/api/me/avatar/", () =>
        HttpResponse.json({ detail: "too many" }, { status: 429 }),
      ),
    );

    renderRoute("/profile");
    await chooseAvatar(fakeFile("face.png", "image/png", 3));

    expect(await screen.findByRole("alert")).toHaveTextContent("1時間に10回まで");
  });

  it("外すと DELETE を送り、画面と上の帯を頭文字に戻す", async () => {
    const receive = vi.fn();
    server.use(
      http.get("/api/me/", () => HttpResponse.json({ ...alice, avatar_url: NEW_AVATAR_URL })),
      http.delete("/api/me/avatar/", () => {
        receive();
        return new HttpResponse(null, { status: 204 });
      }),
    );

    renderRoute("/profile");
    fireEvent.click(await screen.findByRole("button", { name: "画像を外す" }));

    await vi.waitFor(() => {
      expect(imageSrc(avatarRegion())).toBeNull();
    });
    expect(within(profileLink()).getByText("A")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "画像を外す" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "画像を変える" })).toHaveFocus();
    expect(imageSrc(profileLink())).toBeNull();
    expect(receive).toHaveBeenCalledOnce();
  });
});
