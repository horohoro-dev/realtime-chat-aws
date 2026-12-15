import { Check, ChevronLeft, Copy, ImageUp, LoaderCircle, Trash2 } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useId, useRef, useState } from "react";
import { ACCEPTED_AVATAR_TYPES, checkAvatarFile } from "../api/avatarRules.ts";
import { useChangeAvatar, useRemoveAvatar, useUpdateDisplayName } from "../api/queries/me.ts";
import { Alert } from "../components/ui/Alert.tsx";
import { Avatar } from "../components/ui/Avatar.tsx";
import { Button } from "../components/ui/Button.tsx";
import { FileButton } from "../components/ui/FileButton.tsx";
import { Form } from "../components/ui/Form.tsx";
import { Link } from "../components/ui/Link.tsx";
import { TextField } from "../components/ui/TextField.tsx";
import { type SignedInUser, useSignedInUser } from "../hooks/useSignedInUser.ts";
import { useSubmitLock } from "../hooks/useSubmitLock.ts";

const COPIED_MESSAGE_MS = 2_000;

function Section({ title, children }: { title: string; children: ReactNode }) {
  const headingId = useId();
  return (
    <section
      aria-labelledby={headingId}
      className="border-rule border-t pt-5 first:border-t-0 first:pt-0"
    >
      <h3 id={headingId} className="text-kachi mb-3 text-sm font-bold">
        {title}
      </h3>
      {children}
    </section>
  );
}

function AvatarSection({ me }: { me: SignedInUser }) {
  const changeAvatar = useChangeAvatar();
  const removeAvatar = useRemoveAvatar();
  const [fileError, setFileError] = useState<string | null>(null);
  const changeButton = useRef<HTMLButtonElement>(null);
  const outcome = changeAvatar.data?.status;

  function handleSelect(files: File[]) {
    const [file] = files;
    if (file === undefined || removeAvatar.isPending) {
      return;
    }
    const check = checkAvatarFile(file);
    removeAvatar.reset();
    if (!check.ok) {
      changeAvatar.reset();
      setFileError(check.reason);
      return;
    }
    setFileError(null);
    changeAvatar.mutate({ file, contentType: check.contentType });
  }

  function handleRemove() {
    changeAvatar.reset();
    setFileError(null);
    // 外し終えると「画像を外す」のボタンが消えるので、フォーカスを「画像を変える」に移す
    removeAvatar.mutate(undefined, {
      onSuccess: () => {
        changeButton.current?.focus();
      },
    });
  }

  return (
    <Section title="画像">
      <div className="flex flex-wrap items-center gap-5">
        <Avatar
          displayName={me.display_name}
          publicId={me.public_id}
          avatarUrl={me.avatar_url}
          size="lg"
        />
        {me.avatar_enabled ? (
          <div className="flex flex-col items-start gap-2">
            <div className="flex flex-wrap gap-2">
              <FileButton
                ref={changeButton}
                variant="secondary"
                size="sm"
                acceptedFileTypes={ACCEPTED_AVATAR_TYPES}
                allowsMultiple={false}
                onSelect={handleSelect}
                isDisabled={changeAvatar.isPending}
              >
                <ImageUp aria-hidden="true" className="size-4" />
                画像を変える
              </FileButton>
              {me.avatar_url === null ? null : (
                <Button
                  variant="quiet"
                  size="sm"
                  onPress={handleRemove}
                  isDisabled={changeAvatar.isPending}
                  isPending={removeAvatar.isPending}
                >
                  <Trash2 aria-hidden="true" className="size-4" />
                  画像を外す
                </Button>
              )}
            </div>
            <p className="text-nezumi text-xs">
              JPEG、PNG、GIF、WebPで5 MBまで。中央を正方形に切ります。
            </p>
          </div>
        ) : null}
      </div>
      <div role="status">
        {changeAvatar.isPending ? (
          <p className="text-nezumi mt-3 flex items-center gap-2 text-sm">
            <LoaderCircle
              aria-hidden="true"
              className="size-4 animate-spin motion-reduce:animate-none"
            />
            画像を変えています…
          </p>
        ) : null}
      </div>
      <div className="space-y-3 empty:hidden">
        {fileError === null ? null : <Alert tone="error">{fileError}</Alert>}
        {outcome === "failed" ? (
          <Alert tone="error">画像を変えられませんでした。別の画像を選んでください。</Alert>
        ) : null}
        {outcome === "upload_failed" ? (
          <Alert tone="error">画像を送れませんでした。時間をおいてもう一度試してください。</Alert>
        ) : null}
        {outcome === "timed_out" ? (
          <Alert tone="error">
            画像の確認に時間がかかっています。時間をおいてもう一度試してください。
          </Alert>
        ) : null}
        {outcome === "rate_limited" ? (
          <Alert tone="error">
            画像を変えられるのは1時間に10回までです。しばらくしてから、もう一度お試しください。
          </Alert>
        ) : null}
        {changeAvatar.isError ? (
          <Alert tone="error">
            画像を変えられませんでした。しばらくしてから、もう一度お試しください。
          </Alert>
        ) : null}
        {removeAvatar.isError ? (
          <Alert tone="error">
            画像を外せませんでした。しばらくしてから、もう一度お試しください。
          </Alert>
        ) : null}
        {outcome === "ready" ? <Alert tone="success">画像を変えました。</Alert> : null}
      </div>
    </Section>
  );
}

function DisplayNameSection({ me }: { me: SignedInUser }) {
  const updateDisplayName = useUpdateDisplayName();
  const submitLock = useSubmitLock();
  // 利用者が編集した値だけを持つ。編集していない間は、取り直した me の表示名を出す
  const [draft, setDraft] = useState<string | null>(null);
  const displayName = draft ?? me.display_name;
  const sentCurrentInput = updateDisplayName.variables?.display_name === displayName;
  const validationErrors =
    updateDisplayName.data?.status === "invalid" && sentCurrentInput
      ? updateDisplayName.data.errors
      : {};
  const isSaved = updateDisplayName.data?.status === "saved" && sentCurrentInput;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // React Aria の Button は isPending の間 submit を止めるが、入力欄での Enter による送信は止めない
    if (!submitLock.acquire()) {
      return;
    }
    updateDisplayName.mutate({ display_name: displayName }, { onSettled: submitLock.release });
  }

  return (
    <Section title="表示名">
      <div className="space-y-4">
        {updateDisplayName.isError ? (
          <Alert tone="error">
            表示名を保存できませんでした。入力した名前は残っています。しばらくしてから、もう一度お試しください。
          </Alert>
        ) : null}
        {isSaved ? <Alert tone="success">表示名を保存しました。</Alert> : null}
        <Form onSubmit={handleSubmit} validationErrors={validationErrors}>
          {/* 長さと使える文字はバックエンドだけが検査し、合わなければ 400 の display_name の誤りで返る */}
          <TextField
            name="display_name"
            label="表示名"
            description="30文字まで。ほかの人と同じ名前でもかまいません。"
            value={displayName}
            onChange={setDraft}
            isRequired
          />
          <div className="flex justify-end">
            <Button type="submit" isPending={updateDisplayName.isPending}>
              保存する
            </Button>
          </div>
        </Form>
      </div>
    </Section>
  );
}

type CopyState = "idle" | "copied" | "failed";

function IdSection({ publicId }: { publicId: string }) {
  const [copyState, setCopyState] = useState<CopyState>("idle");
  const resetTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(
    () => () => {
      clearTimeout(resetTimer.current);
    },
    [],
  );

  async function copyId() {
    clearTimeout(resetTimer.current);
    try {
      // 安全でないオリジン（https でも localhost でもない）では navigator.clipboard がない
      await navigator.clipboard.writeText(publicId);
      setCopyState("copied");
      resetTimer.current = setTimeout(() => {
        setCopyState("idle");
      }, COPIED_MESSAGE_MS);
    } catch {
      setCopyState("failed");
    }
  }

  return (
    <Section title="ID">
      <p className="text-nezumi mb-3 text-sm leading-relaxed">
        ルームに招待してもらうときは、このIDを相手に伝えてください。IDは変えられません。
      </p>
      <div className="flex items-center gap-2">
        <code className="border-rule bg-aijiro text-sumi min-w-0 flex-1 truncate rounded-md border px-3 py-2 font-mono text-[0.9375rem] select-all">
          {publicId}
        </code>
        <Button
          variant="secondary"
          size="sm"
          onPress={() => {
            void copyId();
          }}
        >
          {copyState === "copied" ? (
            <Check aria-hidden="true" className="size-4" />
          ) : (
            <Copy aria-hidden="true" className="size-4" />
          )}
          IDをコピー
        </Button>
      </div>
      <div role="status">
        {copyState === "copied" ? <p className="text-kachi mt-2 text-sm">コピーしました</p> : null}
        {copyState === "failed" ? (
          <p className="text-akane mt-2 text-sm">
            コピーできませんでした。IDを選んでコピーしてください
          </p>
        ) : null}
      </div>
    </Section>
  );
}

export function ProfilePage() {
  const me = useSignedInUser();
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-lg px-4 py-8 sm:py-10">
        <Link variant="quiet" href="/">
          <ChevronLeft aria-hidden="true" className="size-4" />
          ルームの一覧
        </Link>
        <div className="border-rule bg-paper mt-4 rounded-xl border p-5 shadow-[0_1px_2px_oklch(0.23_0.045_266/0.06)] sm:p-6">
          <h2 className="text-kachi mb-6 text-xl font-bold">プロフィール</h2>
          <div className="space-y-6">
            <AvatarSection me={me} />
            <DisplayNameSection me={me} />
            <IdSection publicId={me.public_id} />
          </div>
        </div>
      </div>
    </div>
  );
}
