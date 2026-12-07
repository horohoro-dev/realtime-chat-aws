import { HttpResponse, http } from "msw";
import { server } from "./server.ts";

export const S3_UPLOAD_URL = "https://attachments.s3.ap-northeast-1.amazonaws.com/";

// テストの画面のオリジン。ブラウザと同じく jsdom も、S3 への POST の前に CORS の preflight を送る
const corsHeaders = { "Access-Control-Allow-Origin": "http://localhost:3000" };

export type ReceivedFile = { name: string; size: number };

// 受けたフォームの項目。送った順にキーを持つ
export type ReceivedForm = ReadonlyMap<string, string | ReceivedFile>;

// Node 26 の Request.formData() は、jsdom の File を含む multipart を読めずに失敗するので、本文を自分で分ける。
// latin1 で読むと1バイトが1文字になるので、ファイルの大きさを文字数で数えられる
async function parseMultipart(request: Request): Promise<ReceivedForm> {
  const match = /boundary=(?:"([^"]+)"|([^;]+))/.exec(request.headers.get("Content-Type") ?? "");
  const delimiter = `--${match?.[1] ?? match?.[2] ?? ""}`;
  const body = new TextDecoder("latin1").decode(await request.arrayBuffer());
  const entries = body
    .split(delimiter)
    .slice(1, -1)
    .map((part): [string, string | ReceivedFile] => {
      const headerEnd = part.indexOf("\r\n\r\n");
      const headers = part.slice(0, headerEnd);
      const value = part.slice(headerEnd + 4, -2);
      const name = /name="([^"]*)"/.exec(headers)?.[1] ?? "";
      const filename = /filename="([^"]*)"/.exec(headers)?.[1];
      return [name, filename === undefined ? value : { name: filename, size: value.length }];
    });
  return new Map(entries);
}

// S3 の署名付き POST を受ける。handle が返した HTTP の状態で応える
export function serveS3Upload(handle: (form: ReceivedForm) => number | Promise<number>) {
  server.use(
    http.options(
      S3_UPLOAD_URL,
      () =>
        new HttpResponse(null, {
          status: 200,
          headers: { ...corsHeaders, "Access-Control-Allow-Methods": "POST" },
        }),
    ),
    http.post(S3_UPLOAD_URL, async ({ request }) => {
      const status = await handle(await parseMultipart(request));
      return new HttpResponse(null, { status, headers: corsHeaders });
    }),
  );
}
