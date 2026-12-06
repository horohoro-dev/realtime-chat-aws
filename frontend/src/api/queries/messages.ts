import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { client } from "../client.ts";
import { createApiError, isApiError } from "../errors.ts";
import { fieldErrorMessages } from "../fieldErrors.ts";
import { openRoomSocket } from "../roomSocket.ts";
import type { components } from "../schema.d.ts";
import { roomKeys } from "./rooms.ts";

type Message = components["schemas"]["Message"];
type MessageRequest = components["schemas"]["MessageRequest"];

export type MessageFieldErrors = Partial<Record<keyof MessageRequest, string[]>>;

export type SendMessageResult =
  | { status: "sent"; message: Message }
  | { status: "invalid"; errors: MessageFieldErrors };

export const messageKeys = {
  list: (roomId: number) => [...roomKeys.detail(roomId), "messages"] as const,
};

// 一覧は id の昇順（API と同じ古い順）に並べ、同じ id のメッセージは1件にする
function mergeMessages(current: Message[], added: Message[]): Message[] {
  const knownIds = new Set(current.map((message) => message.id));
  const fresh = added.filter((message) => !knownIds.has(message.id));
  return fresh.length === 0 ? current : [...current, ...fresh].toSorted((a, b) => a.id - b.id);
}

function addMessage(queryClient: QueryClient, roomId: number, message: Message) {
  queryClient.setQueryData<Message[]>(messageKeys.list(roomId), (current) =>
    current === undefined ? undefined : mergeMessages(current, [message]),
  );
}

// API は最新の50件を古い順に返す。
// 取得の途中に WebSocket で届いたメッセージは取得の結果に含まれないことがあるので、
// 取得した最新のものより新しいキャッシュのメッセージは残す
export function useMessages(roomId: number) {
  const queryClient = useQueryClient();
  const messages = useQuery({
    queryKey: messageKeys.list(roomId),
    queryFn: async ({ client: cache, queryKey }) => {
      const { data, response } = await client.GET("/api/rooms/{room_id}/messages/", {
        params: { path: { room_id: roomId } },
      });
      if (data === undefined) {
        throw createApiError(
          `GET /api/rooms/${roomId}/messages/ が失敗しました（${response.status}）`,
          response.status,
        );
      }
      const newestId = data.at(-1)?.id ?? 0;
      const arrivedLater = (cache.getQueryData<Message[]>(queryKey) ?? []).filter(
        (message) => message.id > newestId,
      );
      return mergeMessages(data, arrivedLater);
    },
  });
  // 404 はルームがないか、メンバーでないことを表す。WebSocket も拒まれるので、つながない
  const isNotFound = isApiError(messages.error) && messages.error.status === 404;

  // 開いている間、新しいメッセージを WebSocket で受ける。
  // つながっていない間のメッセージは WebSocket では届かないので、つながるたびに一覧を取り直す
  useEffect(() => {
    if (isNotFound) {
      return;
    }
    return openRoomSocket(roomId, {
      onOpen: () => {
        void queryClient.invalidateQueries({ queryKey: messageKeys.list(roomId), exact: true });
      },
      onMessage: (message) => {
        addMessage(queryClient, roomId, message);
      },
    });
  }, [isNotFound, queryClient, roomId]);

  return messages;
}

// 400 の body の誤りは、項目ごとの誤りとして返す
export function useSendMessage(roomId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: messageKeys.list(roomId),
    mutationFn: async (body: MessageRequest): Promise<SendMessageResult> => {
      const { data, error, response } = await client.POST("/api/rooms/{room_id}/messages/", {
        params: { path: { room_id: roomId } },
        body,
      });
      const messages = response.status === 400 ? fieldErrorMessages(error, "body") : undefined;
      if (messages !== undefined) {
        return { status: "invalid", errors: { body: messages } };
      }
      if (data === undefined) {
        throw createApiError(
          `POST /api/rooms/${roomId}/messages/ が失敗しました（${response.status}）`,
          response.status,
        );
      }
      return { status: "sent", message: data };
    },
    // 同じメッセージは WebSocket でも届く。一覧には id で1件だけ残す
    onSuccess: (result) => {
      if (result.status === "sent") {
        addMessage(queryClient, roomId, result.message);
      }
    },
  });
}
