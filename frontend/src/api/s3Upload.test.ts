import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { S3_UPLOAD_URL, serveS3Upload } from "../test/s3.ts";
import { server } from "../test/server.ts";
import { uploadToS3 } from "./s3Upload.ts";

const upload = {
  url: S3_UPLOAD_URL,
  fields: { key: "attachments/3/a", "Content-Type": "image/png", policy: "p" },
};

function pngFile() {
  return new File(["abc"], "a.png", { type: "image/png" });
}

describe("uploadToS3", () => {
  it("fields をフォームの項目にし、最後に file を足して送り、進み具合を知らせる", async () => {
    const receiveForm = vi.fn();
    serveS3Upload((form) => {
      receiveForm([...form.keys()], form.get("key"), form.get("file"));
      return 204;
    });
    const onProgress = vi.fn();

    const uploaded = await uploadToS3(upload, pngFile(), onProgress);

    expect(uploaded).toBe(true);
    expect(receiveForm).toHaveBeenCalledExactlyOnceWith(
      ["key", "Content-Type", "policy", "file"],
      "attachments/3/a",
      expect.objectContaining({ name: "a.png", size: 3 }),
    );
    expect(onProgress).toHaveBeenLastCalledWith(1);
  });

  it("S3 が 2xx 以外を返したら false を返す", async () => {
    serveS3Upload(() => 403);

    await expect(uploadToS3(upload, pngFile(), vi.fn())).resolves.toBe(false);
  });

  it("通信に失敗したら false を返す", async () => {
    server.use(http.options(S3_UPLOAD_URL, () => HttpResponse.error()));

    await expect(uploadToS3(upload, pngFile(), vi.fn())).resolves.toBe(false);
  });
});
