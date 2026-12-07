import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import type { SelectedFile } from "../attachmentRules.ts";
import { client } from "../client.ts";
import { createApiError, isApiError } from "../errors.ts";
import { fieldErrorMessages, nestedFieldErrorMessages } from "../fieldErrors.ts";
import { openRoomSocket } from "../roomSocket.ts";
import { uploadToS3 } from "../s3Upload.ts";
import type { components } from "../schema.d.ts";
import { clearUploadProgress, setUploadProgress } from "../uploadProgress.ts";
import { roomKeys } from "./rooms.ts";

type Message = components["schemas"]["Message"];
type CreatedMessage = components["schemas"]["CreatedMessage"];
type UploadingAttachment = components["schemas"]["UploadingAttachment"];
type MessageRequest = components["schemas"]["MessageRequest"];

export type MessageFieldErrors = Partial<Record<keyof MessageRequest, string[]>>;

export type SendMessageInput = { body: string; files: readonly SelectedFile[] };

export type SendMessageResult =
  | { status: "sent"; message: CreatedMessage }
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

// 一覧にあるメッセージは置き換え、ないメッセージは id の順（送った時刻の順）に入れる
function upsertMessage(current: Message[], message: Message): Message[] {
  return current.some((item) => item.id === message.id)
    ? current.map((item) => (item.id === message.id ? message : item))
    : mergeMessages(current, [message]);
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

// 一覧の取得の途中に届いた message.updated。取得の結果はそれより古い状態のことがあるので、
// 取得が終わったときに結果の上から当てる。取得は重なることがあるので、取得ごとに集める
const updatesDuringFetch = new WeakMap<QueryClient, Map<number, Set<Map<number, Message>>>>();

function watchUpdates(queryClient: QueryClient, roomId: number): Map<number, Message> {
  const byRoom =
    updatesDuringFetch.get(queryClient) ?? new Map<number, Set<Map<number, Message>>>();
  const watchers = byRoom.get(roomId) ?? new Set<Map<number, Message>>();
  const collected = new Map<number, Message>();
  watchers.add(collected);
  byRoom.set(roomId, watchers);
  updatesDuringFetch.set(queryClient, byRoom);
  return collected;
}

function unwatchUpdates(queryClient: QueryClient, roomId: number, collected: Map<number, Message>) {
  updatesDuringFetch.get(queryClient)?.get(roomId)?.delete(collected);
}

function noteUpdate(queryClient: QueryClient, roomId: number, message: Message) {
  updatesDuringFetch
    .get(queryClient)
    ?.get(roomId)
    ?.forEach((collected) => {
      collected.set(message.id, message);
    });
}

function updateMessage(queryClient: QueryClient, roomId: number, message: Message) {
  noteUpdate(queryClient, roomId, message);
  if (queryClient.getQueryData<Message[]>(messageKeys.list(roomId)) === undefined) {
    keepEarlyMessage(queryClient, roomId, message);
    return;
  }
  queryClient.setQueryData<Message[]>(messageKeys.list(roomId), (current) =>
    current === undefined ? undefined : upsertMessage(current, message),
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
      const updates = watchUpdates(cache, roomId);
      try {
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
        const merged = mergeMessages(data, [...arrivedLater, ...takeEarlyMessages(cache, roomId)]);
        return [...updates.values()].reduce(upsertMessage, merged);
      } finally {
        unwatchUpdates(cache, roomId, updates);
      }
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
      onMessageUpdated: (message) => {
        updateMessage(queryClient, roomId, message);
      },
    });
  }, [isNotFound, queryClient, roomId]);

  return messages;
}

type UploadPair = { attachment: UploadingAttachment; file: File | undefined };

// 応答の添付と選んだファイルを、ファイル名と大きさで組にする。同じファイルを2つ選んでも、1つずつ組にする
function pairUploads(
  attachments: readonly UploadingAttachment[],
  files: readonly SelectedFile[],
): UploadPair[] {
  return attachments.reduce<{ pairs: UploadPair[]; used: ReadonlySet<string> }>(
    ({ pairs, used }, attachment) => {
      const selected = files.find(
        (item) =>
          !used.has(item.id) &&
          // バックエンドはファイル名の前後の空白を取って残す
          item.file.name.trim() === attachment.filename &&
          item.file.size === attachment.size,
      );
      return {
        pairs: [...pairs, { attachment, file: selected?.file }],
        used: selected === undefined ? used : new Set([...used, selected.id]),
      };
    },
    { pairs: [], used: new Set() },
  ).pairs;
}

async function uploadOne({ attachment, file }: UploadPair): Promise<boolean> {
  if (file === undefined) {
    return false;
  }
  try {
    return await uploadToS3(attachment.upload, file, (ratio) => {
      setUploadProgress(attachment.id, ratio);
    });
  } catch (error) {
    console.error("添付ファイルを S3 に送れませんでした", error);
    return false;
  }
}

// 完了の API の応答で一覧のメッセージを置き換える。WebSocket の message.updated が先に届き、
// 一覧の添付がすでに uploading より進んでいれば、古い応答で戻さない
function applyCompletedMessage(queryClient: QueryClient, roomId: number, message: Message) {
  const cached = queryClient
    .getQueryData<Message[]>(messageKeys.list(roomId))
    ?.find((item) => item.id === message.id);
  if (
    cached !== undefined &&
    !cached.attachments.every((attachment) => attachment.status === "uploading")
  ) {
    return;
  }
  updateMessage(queryClient, roomId, message);
}

// 添付を S3 に並列に送り、終わったら（失敗したものも含めて）完了の API で成否を知らせる。
// 完了の API を呼べなかったときは一覧を取り直す。完了を知らせられなかった添付は、
// 一覧の API が1時間後に failed として返す
async function uploadAttachments(
  queryClient: QueryClient,
  roomId: number,
  message: CreatedMessage,
  files: readonly SelectedFile[],
) {
  const pairs = pairUploads(message.attachments, files);
  const ids = pairs.map(({ attachment }) => attachment.id);
  ids.forEach((id) => {
    setUploadProgress(id, 0);
  });
  try {
    const results = await Promise.all(pairs.map(uploadOne));
    const { data, response } = await client.POST(
      "/api/rooms/{room_id}/messages/{message_id}/attachments/complete/",
      {
        params: { path: { room_id: roomId, message_id: message.id } },
        body: {
          uploaded: ids.filter((_, index) => results[index] === true),
          failed: ids.filter((_, index) => results[index] !== true),
        },
      },
    );
    if (data === undefined) {
      console.error(`添付ファイルの完了を知らせられませんでした（${response.status}）`);
      await refetchMessages(queryClient, roomId);
      return;
    }
    applyCompletedMessage(queryClient, roomId, data);
  } catch (error) {
    console.error("添付ファイルの完了を知らせられませんでした", error);
    await refetchMessages(queryClient, roomId);
  } finally {
    clearUploadProgress(ids);
  }
}

function toMessageRequest({ body, files }: SendMessageInput): MessageRequest {
  if (files.length === 0) {
    return { body };
  }
  return {
    body,
    attachments: files.map(({ file, contentType }) => ({
      filename: file.name,
      content_type: contentType,
      size: file.size,
    })),
  };
}

// 400 の body と attachments の誤りは、項目ごとの誤りとして返す。
// 添付があれば、送信の応答を一覧に足したあと、画面を待たせずに S3 へのアップロードと完了の API を進める
export function useSendMessage(roomId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: messageKeys.list(roomId),
    mutationFn: async (input: SendMessageInput): Promise<SendMessageResult> => {
      const { data, error, response } = await client.POST("/api/rooms/{room_id}/messages/", {
        params: { path: { room_id: roomId } },
        body: toMessageRequest(input),
      });
      if (response.status === 400) {
        const errors: MessageFieldErrors = {
          body: fieldErrorMessages(error, "body"),
          attachments: nestedFieldErrorMessages(
            error,
            "attachments",
            (index) => input.files[index]?.file.name,
          ),
        };
        if (errors.body !== undefined || errors.attachments !== undefined) {
          return { status: "invalid", errors };
        }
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
    onSuccess: (result, input) => {
      if (result.status !== "sent") {
        return;
      }
      addMessage(queryClient, roomId, result.message);
      if (result.message.attachments.length > 0) {
        void uploadAttachments(queryClient, roomId, result.message, input.files);
      }
    },
  });
}
