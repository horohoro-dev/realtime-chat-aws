import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { client } from "../client.ts";
import { createApiError } from "../errors.ts";
import { fieldErrorMessages } from "../fieldErrors.ts";
import type { components } from "../schema.d.ts";

type Me = components["schemas"]["Me"];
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
