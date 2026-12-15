import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { latestSocket, openSocket, receiveOnSocket } from "../test/fakeWebSocket.ts";
import { renderRoute } from "../test/renderRoute.tsx";
import { S3_UPLOAD_URL, serveS3Upload } from "../test/s3.ts";
import { server } from "../test/server.ts";

const MB = 1024 * 1024;
const alice = { id: 1, public_id: "alice", display_name: "alice", attachments_enabled: true };
const bob = { id: 2, public_id: "bob", display_name: "bob" };
const room = { id: 3, name: "雑談", created_by: alice, created_at: "2026-11-02T09:00:00Z" };
const firstMessage = {
  id: 10,
  sender: bob,
  body: "おはようございます",
  created_at: "2026-11-03T09:00:00Z",
  attachments: [],
};

type AttachmentFixture = {
  id: string;
  kind: "image" | "video" | "pdf";
  filename: string;
  size: number;
  status: "uploading" | "processing" | "ready" | "infected" | "failed" | "expired";
  display_status: "none" | "ready" | "failed";
  thumbnail_url: string | null;
  display_url: string | null;
  file_url: string | null;
};

function shownAttachment(
  id: string,
  kind: AttachmentFixture["kind"],
  filename: string,
): AttachmentFixture {
  return {
    id,
    kind,
    filename,
    size: 1000,
    status: "ready",
    display_status: "ready",
    thumbnail_url: `https://bucket.example/thumbnails/${id}.webp`,
    display_url: kind === "pdf" ? null : `https://bucket.example/display/${id}`,
    file_url: `https://bucket.example/display/${id}?download`,
  };
}

function hiddenAttachment(
  id: string,
  filename: string,
  status: AttachmentFixture["status"],
  displayStatus: AttachmentFixture["display_status"] = "none",
): AttachmentFixture {
  return {
    id,
    kind: "video",
    filename,
    size: 1000,
    status,
    display_status: displayStatus,
    thumbnail_url: null,
    display_url: null,
    file_url: null,
  };
}

function messageWith(
  id: number,
  sender: { id: number; public_id: string; display_name: string },
  attachments: AttachmentFixture[],
  createdAt = "2026-11-03T09:10:00Z",
) {
  return { id, sender, body: "", created_at: createdAt, attachments };
}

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

async function chooseFiles(files: File[]) {
  await screen.findByRole("button", { name: "ファイルを添付" });
  fireEvent.change(fileInput(), { target: { files } });
}

function messageList() {
  return screen.getByRole("list", { name: "メッセージ" });
}

function serveMessages(messages: unknown[]) {
  const receiveGet = vi.fn();
  server.use(
    http.get("/api/rooms/3/messages/", () => {
      receiveGet();
      return HttpResponse.json(messages);
    }),
  );
  return receiveGet;
}

beforeEach(() => {
  server.use(
    http.get("/api/me/", () => HttpResponse.json(alice)),
    http.get("/api/rooms/", () => HttpResponse.json([room])),
    http.get("/api/rooms/3/", () => HttpResponse.json(room)),
    http.get("/api/rooms/3/members/", () => HttpResponse.json([])),
  );
});

describe("添付ファイルの選択", () => {
  it("API が添付を使えない環境では、添付のボタンを出さない", async () => {
    server.use(
      http.get("/api/me/", () => HttpResponse.json({ ...alice, attachments_enabled: false })),
    );
    serveMessages([]);

    renderRoute("/rooms/3");

    expect(await screen.findByRole("button", { name: "送信" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "ファイルを添付" })).not.toBeInTheDocument();
  });

  it("決まりに合わないファイルを選ぶと、送信の前に理由を出し、合うファイルだけを送信欄に並べる", async () => {
    const receivePost = vi.fn();
    serveMessages([]);
    server.use(
      http.post("/api/rooms/3/messages/", () => {
        receivePost();
        return HttpResponse.json({}, { status: 500 });
      }),
    );

    renderRoute("/rooms/3");
    await chooseFiles([
      fakeFile("memo.txt", "text/plain", 3),
      fakeFile("big.png", "image/png", 10 * MB + 1),
      fakeFile("long.mp4", "video/mp4", 100 * MB + 1),
      fakeFile("thick.pdf", "application/pdf", 20 * MB + 1),
      fakeFile("photo.png", "image/png", 3),
    ]);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("次のファイルは添付できません。");
    expect(alert).toHaveTextContent("memo.txt：この種類のファイルは添付できません");
    expect(alert).toHaveTextContent("big.png：画像は 10 MB までです");
    expect(alert).toHaveTextContent("long.mp4：動画は 100 MB までです");
    expect(alert).toHaveTextContent("thick.pdf：PDF は 20 MB までです");
    const selected = screen.getByRole("list", { name: "添付するファイル" });
    expect(within(selected).getAllByRole("listitem")).toHaveLength(1);
    expect(selected).toHaveTextContent("photo.png");
    expect(receivePost).not.toHaveBeenCalled();
  });

  it("4つを超えるファイルは並べずに理由を出す", async () => {
    serveMessages([]);

    renderRoute("/rooms/3");
    await chooseFiles(
      ["1.png", "2.png", "3.png", "4.png", "5.png"].map((name) => fakeFile(name, "image/png", 3)),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "5.png：添付は1つのメッセージに 4 つまでです。",
    );
    expect(
      within(screen.getByRole("list", { name: "添付するファイル" })).getAllByRole("listitem"),
    ).toHaveLength(4);
  });

  it("同じ理由が重なっても、理由をすべて出す", async () => {
    const consoleError = vi.spyOn(console, "error");
    serveMessages([]);

    renderRoute("/rooms/3");
    await chooseFiles([
      fakeFile("memo.txt", "text/plain", 3),
      fakeFile("memo.txt", "text/plain", 3),
    ]);

    const alert = await screen.findByRole("alert");
    expect(within(alert).getAllByRole("listitem")).toHaveLength(2);
    expect(consoleError.mock.calls.some(([message]) => String(message).includes("same key"))).toBe(
      false,
    );
  });

  it("本文を入力したあとでもファイルを選べ、選んでも本文は変わらない", async () => {
    serveMessages([]);

    renderRoute("/rooms/3");
    const field = await screen.findByRole("textbox", { name: "メッセージ" });
    fireEvent.change(field, { target: { value: "写真です" } });
    await chooseFiles([fakeFile("photo.png", "image/png", 3)]);

    expect(await screen.findByRole("list", { name: "添付するファイル" })).toHaveTextContent(
      "photo.png",
    );
    expect(field).toHaveValue("写真です");
    expect(fileInput()).not.toHaveValue("写真です");
  });

  it("並べたファイルは、外すボタンで送信欄から外せる", async () => {
    serveMessages([]);

    renderRoute("/rooms/3");
    await chooseFiles([fakeFile("a.png", "image/png", 3), fakeFile("b.pdf", "application/pdf", 3)]);
    fireEvent.click(await screen.findByRole("button", { name: "a.png を外す" }));

    const selected = screen.getByRole("list", { name: "添付するファイル" });
    expect(selected).not.toHaveTextContent("a.png");
    expect(selected).toHaveTextContent("b.pdf");
  });
});

describe("添付ファイルの送信", () => {
  const uploadingPhoto = {
    ...hiddenAttachment("att-1", "photo.png", "uploading"),
    kind: "image" as const,
    size: 3,
    upload: { url: S3_UPLOAD_URL, fields: { key: "attachments/3/att-1", policy: "p1" } },
  };
  const uploadingClip = {
    ...hiddenAttachment("att-2", "clip.mp4", "uploading"),
    size: 3,
    upload: { url: S3_UPLOAD_URL, fields: { key: "attachments/3/att-2", policy: "p2" } },
  };

  it("送信すると、メッセージの送信、S3 へのアップロード、完了の API の順に呼び、メッセージはすぐ一覧に出す", async () => {
    const record = vi.fn();
    const uploadGate: { open: () => void } = { open: () => undefined };
    const uploadOpened = new Promise<void>((resolve) => {
      uploadGate.open = resolve;
    });
    serveMessages([firstMessage]);
    server.use(
      http.post("/api/rooms/3/messages/", async ({ request }) => {
        record("send", await request.json());
        return HttpResponse.json(messageWith(20, alice, [uploadingPhoto, uploadingClip]), {
          status: 201,
        });
      }),
      http.post("/api/rooms/3/messages/20/attachments/complete/", async ({ request }) => {
        record("complete", await request.json());
        return HttpResponse.json(
          messageWith(20, alice, [
            hiddenAttachment("att-1", "photo.png", "processing"),
            hiddenAttachment("att-2", "clip.mp4", "processing"),
          ]),
        );
      }),
    );
    serveS3Upload(async (form) => {
      const file = form.get("file");
      record(
        "upload",
        form.get("key"),
        form.get("policy"),
        typeof file === "string" || file === undefined ? null : file.name,
      );
      await uploadOpened;
      return 204;
    });

    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    await chooseFiles([
      fakeFile("photo.png", "image/png", 3),
      fakeFile("clip.mp4", "video/mp4", 3),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));

    const list = messageList();
    const uploading = await within(list).findAllByRole("progressbar");
    expect(uploading.map((bar) => bar.getAttribute("aria-label"))).toEqual([
      "photo.png のアップロード",
      "clip.mp4 のアップロード",
    ]);
    expect(within(list).getAllByText(/アップロード中/)).toHaveLength(2);
    expect(screen.queryByRole("list", { name: "添付するファイル" })).not.toBeInTheDocument();
    await waitFor(() => {
      expect(record).toHaveBeenCalledTimes(3);
    });
    uploadGate.open();

    await waitFor(() => {
      expect(record).toHaveBeenCalledTimes(4);
    });
    expect(record.mock.calls).toEqual([
      [
        "send",
        {
          body: "",
          attachments: [
            { filename: "photo.png", content_type: "image/png", size: 3 },
            { filename: "clip.mp4", content_type: "video/mp4", size: 3 },
          ],
        },
      ],
      expect.arrayContaining(["upload"]),
      expect.arrayContaining(["upload"]),
      ["complete", { uploaded: ["att-1", "att-2"], failed: [] }],
    ]);
    expect(record.mock.calls.slice(1, 3)).toEqual(
      expect.arrayContaining([
        ["upload", "attachments/3/att-1", "p1", "photo.png"],
        ["upload", "attachments/3/att-2", "p2", "clip.mp4"],
      ]),
    );
    await waitFor(() => {
      expect(within(list).queryByRole("progressbar")).not.toBeInTheDocument();
    });
    expect(within(list).getAllByText("処理中")).toHaveLength(2);
  });

  it("S3 へのアップロードに失敗した添付は、完了の API に failed として知らせる", async () => {
    const receiveComplete = vi.fn();
    serveMessages([firstMessage]);
    server.use(
      http.post("/api/rooms/3/messages/", () =>
        HttpResponse.json(messageWith(20, alice, [uploadingPhoto, uploadingClip]), {
          status: 201,
        }),
      ),
      http.post("/api/rooms/3/messages/20/attachments/complete/", async ({ request }) => {
        receiveComplete(await request.json());
        return HttpResponse.json(
          messageWith(20, alice, [
            hiddenAttachment("att-1", "photo.png", "processing"),
            hiddenAttachment("att-2", "clip.mp4", "failed"),
          ]),
        );
      }),
    );
    serveS3Upload((form) => (form.get("key") === "attachments/3/att-2" ? 403 : 204));

    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    await chooseFiles([
      fakeFile("photo.png", "image/png", 3),
      fakeFile("clip.mp4", "video/mp4", 3),
    ]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));

    expect(await within(messageList()).findByText("送信か処理に失敗しました")).toBeInTheDocument();
    expect(receiveComplete).toHaveBeenCalledExactlyOnceWith({
      uploaded: ["att-1"],
      failed: ["att-2"],
    });
  });

  it("ファイル名の前後に空白があっても、応答の添付と組にしてアップロードする", async () => {
    const receiveComplete = vi.fn();
    serveMessages([firstMessage]);
    server.use(
      http.post("/api/rooms/3/messages/", () =>
        HttpResponse.json(messageWith(20, alice, [uploadingPhoto]), { status: 201 }),
      ),
      http.post("/api/rooms/3/messages/20/attachments/complete/", async ({ request }) => {
        receiveComplete(await request.json());
        return HttpResponse.json(
          messageWith(20, alice, [hiddenAttachment("att-1", "photo.png", "processing")]),
        );
      }),
    );
    serveS3Upload(() => 204);

    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    await chooseFiles([fakeFile(" photo.png ", "image/png", 3)]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));

    await waitFor(() => {
      expect(receiveComplete).toHaveBeenCalledExactlyOnceWith({ uploaded: ["att-1"], failed: [] });
    });
  });

  it("送信の 400 で添付の項目に誤りがあれば、送信の失敗ではなく、その理由を出して添付を残す", async () => {
    serveMessages([firstMessage]);
    server.use(
      http.post("/api/rooms/3/messages/", () =>
        HttpResponse.json(
          { attachments: [{}, { filename: ["この項目は255文字以下にしてください。"] }] },
          { status: 400 },
        ),
      ),
    );

    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    await chooseFiles([fakeFile("a.png", "image/png", 3), fakeFile("b.png", "image/png", 3)]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("添付ファイルを送信できませんでした。");
    expect(alert).toHaveTextContent("b.png：この項目は255文字以下にしてください。");
    expect(alert).not.toHaveTextContent("メッセージを送信できませんでした");
    expect(screen.getByRole("list", { name: "添付するファイル" })).toHaveTextContent("a.png");
  });

  it("サーバーで添付が使えないときの 400 は、その理由を出す", async () => {
    serveMessages([firstMessage]);
    server.use(
      http.post("/api/rooms/3/messages/", () =>
        HttpResponse.json(
          { attachments: ["この環境では添付ファイルを使えません。"] },
          { status: 400 },
        ),
      ),
    );

    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    await chooseFiles([fakeFile("a.png", "image/png", 3)]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "この環境では添付ファイルを使えません。",
    );
  });

  it("完了の API の応答より先に message.updated で進んだ添付は、応答で戻さない", async () => {
    const receiveGet = serveMessages([firstMessage]);
    const completeGate: { open: () => void } = { open: () => undefined };
    const completeOpened = new Promise<void>((resolve) => {
      completeGate.open = resolve;
    });
    const receiveComplete = vi.fn();
    server.use(
      http.post("/api/rooms/3/messages/", () =>
        HttpResponse.json(messageWith(20, alice, [uploadingPhoto]), { status: 201 }),
      ),
      http.post("/api/rooms/3/messages/20/attachments/complete/", async () => {
        await completeOpened;
        receiveComplete();
        return HttpResponse.json(
          messageWith(20, alice, [hiddenAttachment("att-1", "photo.png", "processing")]),
        );
      }),
    );
    serveS3Upload(() => 204);

    const { queryClient } = renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    const socket = latestSocket();
    act(() => {
      openSocket(socket);
    });
    await waitFor(() => {
      expect(receiveGet).toHaveBeenCalledTimes(2);
      expect(queryClient.isFetching()).toBe(0);
    });
    await chooseFiles([fakeFile("photo.png", "image/png", 3)]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));
    await within(messageList()).findByText("photo.png");
    act(() => {
      receiveOnSocket(socket, {
        type: "message.updated",
        message: messageWith(20, alice, [shownAttachment("att-1", "image", "photo.png")]),
      });
    });
    await within(messageList()).findByRole("button", { name: "photo.png を拡大" });
    completeGate.open();

    await waitFor(() => {
      expect(receiveComplete).toHaveBeenCalledOnce();
    });
    await waitFor(() => {
      expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    });
    expect(within(messageList()).getByRole("button", { name: "photo.png を拡大" })).toBeVisible();
    expect(within(messageList()).queryByText("処理中")).not.toBeInTheDocument();
  });

  it("完了の API を呼べなかったら、一覧を取り直す", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const receiveGet = serveMessages([firstMessage]);
    server.use(
      http.post("/api/rooms/3/messages/", () =>
        HttpResponse.json(messageWith(20, alice, [uploadingPhoto]), { status: 201 }),
      ),
      http.post("/api/rooms/3/messages/20/attachments/complete/", () =>
        HttpResponse.json({ detail: "error" }, { status: 500 }),
      ),
    );
    serveS3Upload(() => 204);

    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    expect(receiveGet).toHaveBeenCalledOnce();
    await chooseFiles([fakeFile("photo.png", "image/png", 3)]);
    fireEvent.click(screen.getByRole("button", { name: "送信" }));

    await waitFor(() => {
      expect(receiveGet).toHaveBeenCalledTimes(2);
    });
  });
});

describe("添付ファイルの表示", () => {
  it("送った本人の画面では、処理の途中の添付は読み込み中のアイコンにする", async () => {
    serveMessages([
      messageWith(20, alice, [
        hiddenAttachment("p-1", "uploading.mp4", "uploading"),
        hiddenAttachment("p-2", "processing.mp4", "processing"),
        hiddenAttachment("p-3", "compressing.mp4", "ready", "none"),
      ]),
    ]);

    renderRoute("/rooms/3");

    const attachments = await screen.findByRole("list", { name: "添付ファイル" });
    const items = within(attachments).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    items.forEach((item) => {
      expect(item.querySelector('[aria-busy="true"]')).not.toBeNull();
      expect(item.querySelector('[data-icon="loading"]')).not.toBeNull();
      expect(item).toHaveTextContent("処理中");
    });
  });

  it("送った本人の画面では、失敗した添付は ✕ のアイコンにし、失敗したことを文字でも出す", async () => {
    serveMessages([
      messageWith(20, alice, [
        hiddenAttachment("f-1", "failed.mp4", "failed"),
        hiddenAttachment("f-2", "infected.mp4", "infected"),
        hiddenAttachment("f-3", "not-compressed.mp4", "ready", "failed"),
      ]),
    ]);

    renderRoute("/rooms/3");

    const attachments = await screen.findByRole("list", { name: "添付ファイル" });
    const items = within(attachments).getAllByRole("listitem");
    items.forEach((item) => {
      expect(item.querySelector('[data-icon="failed"]')).not.toBeNull();
      expect(item.querySelector('[data-icon="loading"]')).toBeNull();
    });
    expect(items[0]).toHaveTextContent("送信か処理に失敗しました");
    expect(items[1]).toHaveTextContent("危険なファイルとして検出されたため、表示できません");
    expect(items[2]).toHaveTextContent("送信か処理に失敗しました");
  });

  it("保存期間を過ぎた添付は「保存期間を過ぎたため表示できません」と出す", async () => {
    serveMessages([messageWith(20, bob, [hiddenAttachment("e-1", "old.mp4", "expired", "ready")])]);

    renderRoute("/rooms/3");

    const attachments = await screen.findByRole("list", { name: "添付ファイル" });
    expect(attachments).toHaveTextContent("old.mp4");
    expect(attachments).toHaveTextContent("保存期間を過ぎたため表示できません");
  });

  it("出せる添付はサムネイルを並べ、動画と PDF には種類の印を付ける", async () => {
    serveMessages([
      messageWith(20, bob, [
        shownAttachment("s-1", "image", "photo.png"),
        shownAttachment("s-2", "video", "clip.mp4"),
        shownAttachment("s-3", "pdf", "doc.pdf"),
      ]),
    ]);

    renderRoute("/rooms/3");

    const image = await screen.findByRole("button", { name: "photo.png を拡大" });
    const video = screen.getByRole("button", { name: "clip.mp4 を再生" });
    const pdf = screen.getByRole("link", { name: "doc.pdf を保存" });
    expect(image.querySelector("img")).toHaveAttribute(
      "src",
      "https://bucket.example/thumbnails/s-1.webp",
    );
    expect(image).not.toHaveTextContent("動画");
    expect(video).toHaveTextContent("動画");
    expect(pdf).toHaveTextContent("PDF");
  });

  it("画像のサムネイルを押すと、表示用の画像を大きく出し、保存のリンクは file_url を指す", async () => {
    serveMessages([messageWith(20, bob, [shownAttachment("s-1", "image", "photo.png")])]);

    renderRoute("/rooms/3");
    fireEvent.click(await screen.findByRole("button", { name: "photo.png を拡大" }));

    const dialog = await screen.findByRole("dialog", { name: "photo.png" });
    expect(within(dialog).getByRole("img", { name: "photo.png" })).toHaveAttribute(
      "src",
      "https://bucket.example/display/s-1",
    );
    expect(within(dialog).getByRole("link", { name: "保存する" })).toHaveAttribute(
      "href",
      "https://bucket.example/display/s-1?download",
    );
  });

  it("動画のサムネイルを押すと、表示用の動画を <video> で再生し、保存のリンクは file_url を指す", async () => {
    serveMessages([messageWith(20, bob, [shownAttachment("s-2", "video", "clip.mp4")])]);

    renderRoute("/rooms/3");
    fireEvent.click(await screen.findByRole("button", { name: "clip.mp4 を再生" }));

    const dialog = await screen.findByRole("dialog", { name: "clip.mp4" });
    const video = dialog.querySelector("video");
    expect(video).toHaveAttribute("src", "https://bucket.example/display/s-2");
    expect(video).toHaveAttribute("controls");
    expect(within(dialog).getByRole("link", { name: "保存する" })).toHaveAttribute(
      "href",
      "https://bucket.example/display/s-2?download",
    );
  });

  it("PDF のサムネイルは、file_url を保存するリンクにする", async () => {
    serveMessages([messageWith(20, bob, [shownAttachment("s-3", "pdf", "doc.pdf")])]);

    renderRoute("/rooms/3");

    expect(await screen.findByRole("link", { name: "doc.pdf を保存" })).toHaveAttribute(
      "href",
      "https://bucket.example/display/s-3?download",
    );
  });
});

describe("message.updated の受信", () => {
  const ownMessage = {
    ...messageWith(20, alice, [hiddenAttachment("u-1", "photo.png", "processing")]),
    created_at: "2026-11-03T09:10:00Z",
  };
  const laterMessage = {
    id: 30,
    sender: bob,
    body: "あとのメッセージ",
    created_at: "2026-11-03T09:30:00Z",
    attachments: [],
  };

  // つながると一覧を取り直すので、取り直しが終わってから届いたことにする
  async function openChat(receiveGet: () => void) {
    const { queryClient } = renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    const socket = latestSocket();
    act(() => {
      openSocket(socket);
    });
    await waitFor(() => {
      expect(receiveGet).toHaveBeenCalledTimes(2);
      expect(queryClient.isFetching()).toBe(0);
    });
    return socket;
  }

  it("一覧にあるメッセージは、届いたメッセージに置き換える", async () => {
    const receiveGet = serveMessages([firstMessage, ownMessage]);

    const socket = await openChat(receiveGet);
    expect(within(messageList()).getByText("処理中")).toBeInTheDocument();
    act(() => {
      receiveOnSocket(socket, {
        type: "message.updated",
        message: { ...ownMessage, attachments: [shownAttachment("u-1", "image", "photo.png")] },
      });
    });

    expect(
      await within(messageList()).findByRole("button", { name: "photo.png を拡大" }),
    ).toBeInTheDocument();
    expect(within(messageList()).queryByText("処理中")).not.toBeInTheDocument();
    expect(messageList().querySelectorAll(":scope > li")).toHaveLength(2);
  });

  it("一覧の取り直しの途中に届いた更新は、取り直しの古い結果で戻さない", async () => {
    serveMessages([firstMessage, ownMessage]);
    renderRoute("/rooms/3");
    await screen.findByText("おはようございます");
    expect(within(messageList()).getByText("処理中")).toBeInTheDocument();
    const getGate: { open: () => void } = { open: () => undefined };
    const getOpened = new Promise<void>((resolve) => {
      getGate.open = resolve;
    });
    const receiveGet = vi.fn();
    server.use(
      http.get("/api/rooms/3/messages/", async () => {
        receiveGet();
        await getOpened;
        return HttpResponse.json([firstMessage, ownMessage]);
      }),
    );
    const socket = latestSocket();
    act(() => {
      openSocket(socket);
    });
    await waitFor(() => {
      expect(receiveGet).toHaveBeenCalledOnce();
    });

    act(() => {
      receiveOnSocket(socket, {
        type: "message.updated",
        message: { ...ownMessage, attachments: [shownAttachment("u-1", "image", "photo.png")] },
      });
    });
    getGate.open();

    await waitFor(() => {
      expect(within(messageList()).queryByText("処理中")).not.toBeInTheDocument();
    });
    expect(
      within(messageList()).getByRole("button", { name: "photo.png を拡大" }),
    ).toBeInTheDocument();
  });

  it("一覧にないメッセージは、新しいメッセージとして時刻の順に入れる", async () => {
    const receiveGet = serveMessages([firstMessage, laterMessage]);

    const socket = await openChat(receiveGet);
    act(() => {
      receiveOnSocket(socket, {
        type: "message.updated",
        message: messageWith(20, bob, [shownAttachment("n-1", "image", "lunch.png")]),
      });
    });

    await within(messageList()).findByRole("button", { name: "lunch.png を拡大" });
    const items = messageList().querySelectorAll(":scope > li");
    expect([...items].map((item) => item.textContent)).toEqual([
      expect.stringContaining("おはようございます"),
      expect.not.stringContaining("メッセージ"),
      expect.stringContaining("あとのメッセージ"),
    ]);
    expect(items[1]?.querySelector('[aria-label="lunch.png を拡大"]')).not.toBeNull();
  });
});
