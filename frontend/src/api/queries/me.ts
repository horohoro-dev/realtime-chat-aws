import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { client } from "../client.ts";
import { createApiError } from "../errors.ts";
import { fieldErrorMessages } from "../fieldErrors.ts";
import { uploadToS3 } from "../s3Upload.ts";
import type { components } from "../schema.d.ts";

type Me = components["schemas"]["Me"];
type AvatarContentType = components["schemas"]["AvatarContentTypeEnum"];
type AvatarCompleteResult = components["schemas"]["AvatarCompleteResult"];
type DisplayNameRequest = components["schemas"]["PatchedMeUpdateRequest"];

export type DisplayNameFieldErrors = Partial<Record<keyof DisplayNameRequest, string[]>>;

export type UpdateDisplayNameResult =
  | { status: "saved"; me: Me }
  | { status: "invalid"; errors: DisplayNameFieldErrors };

export const meKeys = {
  all: ["me"] as const,
};

// 未ログインのとき API は 403 を返す。null を未ログインとして返し、再試行させない。
// 表示名をまだ決めていない利用者は、display_name が null で返る
export function useMe() {
  return useQuery({
    queryKey: meKeys.all,
    queryFn: async () => {
      const { data, response } = await client.GET("/api/me/");
      if (response.status === 403) {
        return null;
      }
      if (data === undefined) {
        throw createApiError(`GET /api/me/ が失敗しました（${response.status}）`, response.status);
      }
      return data;
    },
  });
}

// 決まりに合わない表示名は、400 の display_name の誤りとして返す
export function useUpdateDisplayName() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: DisplayNameRequest): Promise<UpdateDisplayNameResult> => {
      const { data, error, response } = await client.PATCH("/api/me/", { body });
      const messages =
        response.status === 400 ? fieldErrorMessages(error, "display_name") : undefined;
      if (messages !== undefined) {
        return { status: "invalid", errors: { display_name: messages } };
      }
      if (data === undefined) {
        throw createApiError(
          `PATCH /api/me/ が失敗しました（${response.status}）`,
          response.status,
        );
      }
      return { status: "saved", me: data };
    },
    onSuccess: async (result) => {
      if (result.status === "saved") {
        // 保存の前に始まった取得の応答が、保存した表示名を古い値で上書きしないようにする
        await queryClient.cancelQueries({ queryKey: meKeys.all });
        queryClient.setQueryData(meKeys.all, result.me);
      }
    },
  });
}

export const AVATAR_POLL_INTERVAL_MS = 2_000;
export const AVATAR_POLL_LIMIT_MS = 2 * 60_000;

// failed は、検査か処理に失敗した画像と、脅威が見つかった画像。
// upload_failed は S3 に送れなかったとき、timed_out は2分たっても処理が終わらなかったとき
export type ChangeAvatarResult =
  | { status: "ready" }
  | { status: "failed" }
  | { status: "upload_failed" }
  | { status: "timed_out" }
  | { status: "rate_limited" };

function delay(ms: number) {
  return new Promise<void>((resolve) => {
    setTimeout(resolve, ms);
  });
}

// 完了の API は、検査か処理の途中なら 202 を返す。202 の間は呼び直し、deadline を過ぎたら null を返す
async function completeAvatar(
  avatarId: string,
  uploaded: boolean,
  deadline: number,
): Promise<AvatarCompleteResult | null> {
  const { data, response } = await client.POST("/api/me/avatar/{avatar_id}/complete/", {
    params: { path: { avatar_id: avatarId } },
    body: { uploaded },
  });
  if (data === undefined) {
    throw createApiError(
      `POST /api/me/avatar/${avatarId}/complete/ が失敗しました（${response.status}）`,
      response.status,
    );
  }
  if (response.status !== 202) {
    return data;
  }
  if (Date.now() + AVATAR_POLL_INTERVAL_MS > deadline) {
    return null;
  }
  await delay(AVATAR_POLL_INTERVAL_MS);
  return completeAvatar(avatarId, uploaded, deadline);
}

// 画像の変更を始め、S3 に送り、処理が終わるまで待つ。S3 に送れなかったときも完了の API に知らせ、
// API が画像を failed にする
export function useChangeAvatar() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      file,
      contentType,
    }: {
      file: File;
      contentType: AvatarContentType;
    }): Promise<ChangeAvatarResult> => {
      const started = await client.POST("/api/me/avatar/", {
        body: { content_type: contentType, size: file.size },
      });
      if (started.response.status === 429) {
        return { status: "rate_limited" };
      }
      if (started.data === undefined) {
        throw createApiError(
          `POST /api/me/avatar/ が失敗しました（${started.response.status}）`,
          started.response.status,
        );
      }
      const uploaded = await uploadToS3(started.data.upload, file, () => undefined);
      const result = await completeAvatar(
        started.data.id,
        uploaded,
        Date.now() + AVATAR_POLL_LIMIT_MS,
      );
      if (!uploaded) {
        console.error("プロフィール画像を S3 に送れませんでした");
        return { status: "upload_failed" };
      }
      if (result === null) {
        return { status: "timed_out" };
      }
      if (result.status !== "ready") {
        return { status: "failed" };
      }
      if (result.me === undefined) {
        await queryClient.invalidateQueries({ queryKey: meKeys.all });
      } else {
        await queryClient.cancelQueries({ queryKey: meKeys.all });
        queryClient.setQueryData(meKeys.all, result.me);
      }
      return { status: "ready" };
    },
  });
}

export function useRemoveAvatar() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { response } = await client.DELETE("/api/me/avatar/");
      if (!response.ok) {
        throw createApiError(
          `DELETE /api/me/avatar/ が失敗しました（${response.status}）`,
          response.status,
        );
      }
    },
    onSuccess: async () => {
      await queryClient.cancelQueries({ queryKey: meKeys.all });
      queryClient.setQueryData<Me | null>(meKeys.all, (current) =>
        current === undefined || current === null ? current : { ...current, avatar_url: null },
      );
    },
  });
}

// Django のセッションを終え、返った URL へページごと移る。
// Cognito を使う環境では Cognito のログアウトの URL が返り、そこで Cognito のセッションも終わる。
// 応答の前にボタンが画面から消えても移るよう、移る処理はフックの onSuccess に置く
export function useLogout() {
  return useMutation({
    mutationFn: async (): Promise<string> => {
      const { data, response } = await client.POST("/api/logout/");
      if (data === undefined) {
        throw createApiError(
          `POST /api/logout/ が失敗しました（${response.status}）`,
          response.status,
        );
      }
      return data.next_url;
    },
    onSuccess: (nextUrl) => {
      window.location.assign(nextUrl);
    },
  });
}
