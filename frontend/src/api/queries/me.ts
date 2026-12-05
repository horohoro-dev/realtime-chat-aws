import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { client } from "../client.ts";
import { createApiError } from "../errors.ts";
import { fieldErrorMessages } from "../fieldErrors.ts";
import type { components } from "../schema.d.ts";

type Me = components["schemas"]["Me"];
type UsernameRequest = components["schemas"]["UsernameRequest"];

export type UsernameFieldErrors = Partial<Record<keyof UsernameRequest, string[]>>;

export type ChooseUsernameResult =
  | { status: "chosen"; me: Me }
  | { status: "invalid"; errors: UsernameFieldErrors };

export const meKeys = {
  all: ["me"] as const,
};

// 未ログインのとき API は 403 を返す。null を未ログインとして返し、再試行させない。
// 利用者名をまだ決めていない利用者は、username が null で返る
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

// 決まりに合わない名前と、ほかの人が使っている名前は、400 の username の誤りとして返す
export function useChooseUsername() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: UsernameRequest): Promise<ChooseUsernameResult> => {
      const { data, error, response } = await client.POST("/api/me/username/", { body });
      const messages = response.status === 400 ? fieldErrorMessages(error, "username") : undefined;
      if (messages !== undefined) {
        return { status: "invalid", errors: { username: messages } };
      }
      if (data === undefined) {
        throw createApiError(
          `POST /api/me/username/ が失敗しました（${response.status}）`,
          response.status,
        );
      }
      return { status: "chosen", me: data };
    },
    onSuccess: (result) => {
      if (result.status === "chosen") {
        queryClient.setQueryData(meKeys.all, result.me);
      }
    },
  });
}

// Django のセッションを終え、画面が次に移る URL を返す。
// Cognito を使う環境では Cognito のログアウトの URL が返り、そこで Cognito のセッションも終わる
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
  });
}
