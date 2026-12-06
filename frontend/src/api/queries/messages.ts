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
  const fresh = [...new Map(added.map((message) => [message.id, message])).values()].filter(
    (message) => !knownIds.has(message.id),
  );
  return fresh.length === 0 ? current : [...current, ...fresh].toSorted((a, b) => a.id - b.id);
}

// 呼んだ後に始まる取得で一覧を取る。TanStack Query の invalidateQueries は、
// データのないクエリが取得の途中なら、その取得の結果を返すだけなので、先に cancelQueries で打ち切る
async function refetchMessages(queryClient: QueryClient, roomId: number) {
  const queryKey = messageKeys.list(roomId);
  await queryClient.cancelQueries({ queryKey, exact: true });
  await queryClient.invalidateQueries({ queryKey, exact: true });
}

// 一覧をまだ取れていない間に届いたメッセージ。取得の途中に届いたものは、その取得の結果に
// 含まれないことがあるので、取得が終わったときに一覧に足す
const earlyMessages = new WeakMap<QueryClient, Map<number, Message[]>>();

function keepEarlyMessage(queryClient: QueryClient, roomId: number, message: Message) {
  const byRoom = earlyMessages.get(queryClient) ?? new Map<number, Message[]>();
  byRoom.set(roomId, [...(byRoom.get(roomId) ?? []), message]);
  earlyMessages.set(queryClient, byRoom);
}

function takeEarlyMessages(queryClient: QueryClient, roomId: number): Message[] {
  const byRoom = earlyMessages.get(queryClient);
  const messages = byRoom?.get(roomId) ?? [];
  byRoom?.delete(roomId);
  return messages;
}

function addMessage(queryClient: QueryClient, roomId: number, message: Message) {
  if (queryClient.getQueryData<Message[]>(messageKeys.list(roomId)) === undefined) {
    keepEarlyMessage(queryClient, roomId, message);
    return;
  }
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
      return mergeMessages(data, [...arrivedLater, ...takeEarlyMessages(cache, roomId)]);
    },
  });
  // 404 はルームがないか、メンバーでないことを表す。WebSocket も拒まれるので、つながない
  const isNotFound = isApiError(messages.error) && messages.error.status === 404;

  // 開いている間、新しいメッセージを WebSocket で受ける。
  // つながっていない間のメッセージは WebSocket では届かないので、つながるたびに一覧を取り直す。
  // 切れたときも取り直す。ログアウトやメンバーからの削除で拒まれ続けるときは、
  // 取り直しの 403 と 404 で、ログインとルームの確かめ直し（queryClient.ts）に進む。
  // WebSocket が使えない環境では、つなぎ直しの間隔で一覧を取り直すことになる
  useEffect(() => {
    if (isNotFound) {
      return;
    }
    return openRoomSocket(roomId, {
      onOpen: () => {
        void refetchMessages(queryClient, roomId);
      },
      onClose: () => {
        void refetchMessages(queryClient, roomId);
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
