import { FileText, Film, Image, Paperclip, SendHorizontal, X } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { useParams } from "react-router";
import {
  ACCEPTED_CONTENT_TYPES,
  formatFileSize,
  type SelectedFile,
  selectFiles,
} from "../api/attachmentRules.ts";
import { useSendMessage } from "../api/queries/messages.ts";
import { useRoom } from "../api/queries/rooms.ts";
import { Alert } from "../components/ui/Alert.tsx";
import { Button } from "../components/ui/Button.tsx";
import { FileButton } from "../components/ui/FileButton.tsx";
import { Form } from "../components/ui/Form.tsx";
import { Link } from "../components/ui/Link.tsx";
import { MessageField } from "../components/ui/MessageField.tsx";
import { Noren } from "../components/ui/Noren.tsx";
import { useSignedInUser } from "../hooks/useSignedInUser.ts";
import { useSubmitLock } from "../hooks/useSubmitLock.ts";
import { saveLastRoomId } from "../lastRoom.ts";
import { ChatMessages } from "./ChatMessages.tsx";
import { InviteButton, MembersButton, MembersPanel } from "./RoomMembers.tsx";
import { RoomSidebar } from "./RoomSidebar.tsx";

// バックエンドの URL は room_id を正の整数としてだけ受け付ける
function parseRoomId(value: string | undefined): number | null {
  if (value === undefined || !/^[1-9]\d*$/.test(value)) {
    return null;
  }
  const roomId = Number(value);
  return Number.isSafeInteger(roomId) ? roomId : null;
}

function CenterMessage({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-md px-4 pt-[12vh]">{children}</div>;
}

function RoomNotFound() {
  return (
    <CenterMessage>
      <div className="border-rule bg-paper rounded-xl border p-6">
        <h2 className="text-kachi text-lg font-bold">ルームが見つかりません</h2>
        <p className="text-nezumi mt-1.5 mb-5 text-sm leading-relaxed">
          URL が正しいか確かめてください。招待されていないルームは開けません。
        </p>
        <Link variant="secondary" href="/">
          ルームの一覧に戻る
        </Link>
      </div>
    </CenterMessage>
  );
}

function SelectedFileIcon({ kind }: { kind: SelectedFile["kind"] }) {
  switch (kind) {
    case "image":
      return <Image aria-hidden="true" className="text-nezumi size-4 shrink-0" />;
    case "video":
      return <Film aria-hidden="true" className="text-nezumi size-4 shrink-0" />;
    case "pdf":
      return <FileText aria-hidden="true" className="text-nezumi size-4 shrink-0" />;
  }
}

function SelectedFiles({
  files,
  onRemove,
}: {
  files: readonly SelectedFile[];
  onRemove: (id: string) => void;
}) {
  if (files.length === 0) {
    return null;
  }
  return (
    <ul aria-label="添付するファイル" className="flex flex-wrap gap-2">
      {files.map((selected) => (
        <li
          key={selected.id}
          className="border-rule bg-paper flex max-w-full items-center gap-2 rounded-md border py-1 pr-1 pl-2.5 text-[0.8125rem]"
        >
          <SelectedFileIcon kind={selected.kind} />
          <span className="text-sumi min-w-0 truncate">{selected.file.name}</span>
          <span className="text-nezumi shrink-0 text-xs">{formatFileSize(selected.file.size)}</span>
          <Button
            variant="quiet"
            size="sm"
            aria-label={`${selected.file.name} を外す`}
            onPress={() => {
              onRemove(selected.id);
            }}
          >
            <X aria-hidden="true" className="size-4" />
          </Button>
        </li>
      ))}
    </ul>
  );
}

type FileError = { id: string; message: string };

function toFileErrors(messages: readonly string[]): FileError[] {
  return messages.map((message) => ({ id: crypto.randomUUID(), message }));
}

function FileErrors({ title, errors }: { title: string; errors: readonly FileError[] }) {
  if (errors.length === 0) {
    return null;
  }
  return (
    <Alert tone="error">
      <p>{title}</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-5">
        {errors.map((error) => (
          <li key={error.id}>{error.message}</li>
        ))}
      </ul>
    </Alert>
  );
}

function MessageForm({ roomId, roomName }: { roomId: number; roomName: string }) {
  // edits は入力が変わるたびに増える。同じ本文を打ち直した場合も含めて、送信の途中に入力が変わったかをこの回数で見分ける
  const [draft, setDraft] = useState({ body: "", edits: 0 });
  const [files, setFiles] = useState<readonly SelectedFile[]>([]);
  const [fileErrors, setFileErrors] = useState<readonly FileError[]>([]);
  // 送信の 400 で返った、添付の項目の誤り
  const [attachmentErrors, setAttachmentErrors] = useState<readonly FileError[]>([]);
  // API の設定に添付の置き場所がない環境では、添付のボタンを出さない
  const attachmentsEnabled = useSignedInUser().attachments_enabled;
  const sendMessage = useSendMessage(roomId);
  const submitLock = useSubmitLock();
  // 送った値から入力が変わったら、その値への誤りは出さない
  const bodyErrors =
    sendMessage.data?.status === "invalid" && sendMessage.variables?.body === draft.body
      ? sendMessage.data.errors.body
      : undefined;
  const validationErrors: Record<string, string[]> =
    bodyErrors === undefined ? {} : { body: bodyErrors };

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // 本文も添付もないときは、誤りを出さずに何もしない。
    // バックエンドは本文の前後の空白を取り除くので、空白だけの本文も空として扱う
    if (draft.body.trim() === "" && files.length === 0) {
      return;
    }
    // 送信の途中は送信のボタンが submit でなくなるが、Enter での送信は止まらない
    if (!submitLock.acquire()) {
      return;
    }
    const editsAtSend = draft.edits;
    const sentFiles = files;
    sendMessage.mutate(
      { body: draft.body, files: sentFiles },
      {
        onSuccess: (result) => {
          if (result.status === "sent") {
            // 送信の途中に打ち始めた次の本文と、選んだ次のファイルは残す
            setDraft((current) =>
              current.edits === editsAtSend ? { body: "", edits: current.edits + 1 } : current,
            );
            setFiles((current) => current.filter((selected) => !sentFiles.includes(selected)));
            setFileErrors([]);
            setAttachmentErrors([]);
            return;
          }
          setAttachmentErrors(toFileErrors(result.errors.attachments ?? []));
        },
        onSettled: submitLock.release,
      },
    );
  }

  function handleChange(value: string) {
    setDraft((current) => ({ body: value, edits: current.edits + 1 }));
  }

  function handleSelectFiles(selectedFiles: File[]) {
    const selection = selectFiles(files, selectedFiles);
    setFiles([...files, ...selection.added]);
    setFileErrors(toFileErrors(selection.errors));
    setAttachmentErrors([]);
  }

  function handleRemoveFile(id: string) {
    setFiles(files.filter((selected) => selected.id !== id));
    setFileErrors([]);
    setAttachmentErrors([]);
  }

  return (
    <div className="border-rule bg-aijiro shrink-0 border-t">
      <div className="mx-auto max-w-3xl space-y-2 px-3 pt-3 pb-3 sm:px-6 sm:pb-4">
        {sendMessage.isError ? (
          <Alert tone="error">
            メッセージを送信できませんでした。入力した内容は残っています。もう一度送信してください。
          </Alert>
        ) : null}
        <FileErrors title="次のファイルは添付できません。" errors={fileErrors} />
        <FileErrors title="添付ファイルを送信できませんでした。" errors={attachmentErrors} />
        <SelectedFiles files={files} onRemove={handleRemoveFile} />
        <Form onSubmit={handleSubmit} validationErrors={validationErrors}>
          {/* 本文の文字数の上限はバックエンドだけが検査し、超えたら 400 の body の誤りで返る。
              本文も添付もないときの送信は handleSubmit が止める */}
          <MessageField
            name="body"
            label="メッセージ"
            placeholder={`${roomName} にメッセージを送信`}
            hint="Enter で送信、Shift + Enter で改行"
            value={draft.body}
            onChange={handleChange}
            action={
              <span className="flex items-center gap-1">
                {attachmentsEnabled ? (
                  <FileButton
                    label="ファイルを添付"
                    acceptedFileTypes={ACCEPTED_CONTENT_TYPES}
                    onSelect={handleSelectFiles}
                  >
                    <Paperclip aria-hidden="true" className="size-4" />
                  </FileButton>
                ) : null}
                <Button type="submit" size="sm" isPending={sendMessage.isPending}>
                  <SendHorizontal aria-hidden="true" className="size-4" />
                  送信
                </Button>
              </span>
            }
          />
        </Form>
      </div>
    </div>
  );
}

function ChatRoom({ roomId }: { roomId: number }) {
  const room = useRoom(roomId);
  const publicId = useSignedInUser().public_id;
  const roomFound = room.data !== undefined && room.data !== null;

  useEffect(() => {
    if (roomFound) {
      saveLastRoomId(publicId, roomId);
    }
  }, [publicId, roomId, roomFound]);

  if (room.isPending) {
    return (
      <CenterMessage>
        <p role="status" className="text-nezumi text-center text-sm">
          ルームを読み込んでいます…
        </p>
      </CenterMessage>
    );
  }
  // 取り直しが失敗しても、前に取れたルームがあれば画面を出したままにする
  if (room.data === undefined) {
    return (
      <CenterMessage>
        <Alert tone="error">
          ルームを読み込めませんでした。しばらくしてから、ページを再読み込みしてください。
        </Alert>
      </CenterMessage>
    );
  }
  if (room.data === null) {
    return <RoomNotFound />;
  }
  return (
    <>
      <section aria-label={room.data.name} className="flex min-w-0 flex-1 flex-col">
        <Noren>
          <h2 className="min-w-0 flex-1 truncate text-lg font-bold tracking-wide">
            {room.data.name}
          </h2>
          <MembersButton roomId={roomId} />
          <InviteButton roomId={roomId} />
        </Noren>
        <ChatMessages roomId={roomId} />
        <MessageForm roomId={roomId} roomName={room.data.name} />
      </section>
      <MembersPanel roomId={roomId} />
    </>
  );
}

export function ChatPage() {
  const roomId = parseRoomId(useParams().roomId);
  return (
    <div className="flex h-full">
      <RoomSidebar currentRoomId={roomId} />
      {roomId === null ? <RoomNotFound /> : <ChatRoom key={roomId} roomId={roomId} />}
    </div>
  );
}
