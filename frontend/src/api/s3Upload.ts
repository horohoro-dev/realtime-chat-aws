import type { components } from "./schema.d.ts";

export type PresignedPost = components["schemas"]["UploadingAttachment"]["upload"];

// S3 の署名付き POST にファイルを送り、成功したかを返す。失敗しても例外にはしない。
// ブラウザで送信の進み具合（upload の progress イベント）を取れるのは XMLHttpRequest だけ。
// S3 は、フォームの項目の最後に file が来ることを求める
export function uploadToS3(
  upload: PresignedPost,
  file: File,
  onProgress: (ratio: number) => void,
): Promise<boolean> {
  return new Promise((resolve) => {
    const form = new FormData();
    Object.entries(upload.fields).forEach(([name, value]) => {
      form.append(name, value);
    });
    form.append("file", file);
    const request = new XMLHttpRequest();
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(event.loaded / event.total);
      }
    };
    request.onload = () => {
      resolve(request.status >= 200 && request.status < 300);
    };
    request.onerror = () => {
      resolve(false);
    };
    request.onabort = () => {
      resolve(false);
    };
    request.ontimeout = () => {
      resolve(false);
    };
    request.open("POST", upload.url);
    request.send(form);
  });
}
