import { HttpResponse, http } from "msw";
import { server } from "./server.ts";

export const S3_UPLOAD_URL = "https://attachments.s3.ap-northeast-1.amazonaws.com/";

// テストの画面のオリジン。ブラウザと同じく jsdom も、S3 への POST の前に CORS の preflight を送る
const corsHeaders = { "Access-Control-Allow-Origin": "http://localhost:3000" };

// S3 の署名付き POST を受ける。handle が返した HTTP の状態で応える
export function serveS3Upload(handle: (form: FormData) => number | Promise<number>) {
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
      const status = await handle(await request.formData());
      return new HttpResponse(null, { status, headers: corsHeaders });
    }),
  );
}
