import { Download, FileText, FileX, Film, Image, LoaderCircle, Play } from "lucide-react";
import type { ReactNode } from "react";
import { formatFileSize, kindLabel } from "../api/attachmentRules.ts";
import type { components } from "../api/schema.d.ts";
import { useUploadProgress } from "../api/uploadProgress.ts";
import { Button } from "../components/ui/Button.tsx";
import { Dialog, DialogTrigger } from "../components/ui/Dialog.tsx";
import { Link } from "../components/ui/Link.tsx";
import { ProgressBar } from "../components/ui/ProgressBar.tsx";

type Attachment = components["schemas"]["Attachment"];
type DisplayStatus = components["schemas"]["DisplayStatusEnum"];

type AttachmentView = "shown" | "pending" | "failed" | "infected" | "expired";

// 出せる添付は status と display_status がどちらも ready のもの。
// 処理の途中と失敗の添付は、送った本人にだけ届く
function readyView(displayStatus: DisplayStatus): AttachmentView {
  switch (displayStatus) {
    case "ready":
      return "shown";
    case "failed":
      return "failed";
    case "none":
      return "pending";
  }
}

function viewOf(attachment: Attachment): AttachmentView {
  switch (attachment.status) {
    case "ready":
      return readyView(attachment.display_status);
    case "uploading":
    case "processing":
      return "pending";
    case "failed":
      return "failed";
    case "infected":
      return "infected";
    case "expired":
      return "expired";
  }
}

function KindIcon({ kind }: { kind: Attachment["kind"] }) {
  switch (kind) {
    case "image":
      return <Image aria-hidden="true" className="size-5" />;
    case "video":
      return <Film aria-hidden="true" className="size-5" />;
    case "pdf":
      return <FileText aria-hidden="true" className="size-5" />;
  }
}

function Thumbnail({ attachment }: { attachment: Attachment }) {
  if (attachment.thumbnail_url === null) {
    return (
      <span className="text-nezumi">
        <KindIcon kind={attachment.kind} />
      </span>
    );
  }
  return (
    <img src={attachment.thumbnail_url} alt="" loading="lazy" className="size-full object-cover" />
  );
}

// 動画と PDF のサムネイルに付ける種類の印
function KindBadge({ attachment }: { attachment: Attachment }) {
  if (attachment.kind === "image") {
    return null;
  }
  return (
    <span className="bg-kachi/80 absolute bottom-1 left-1 inline-flex items-center gap-0.5 rounded-sm px-1 py-0.5 text-[0.625rem] leading-none font-semibold text-white">
      {attachment.kind === "video" ? (
        <Play aria-hidden="true" className="size-2.5 fill-current" />
      ) : null}
      {kindLabel(attachment.kind)}
    </span>
  );
}

function SaveLink({ attachment }: { attachment: Attachment }) {
  if (attachment.file_url === null) {
    return null;
  }
  return (
    <Link variant="secondary" href={attachment.file_url} download={attachment.filename}>
      <Download aria-hidden="true" className="size-4" />
      保存する
    </Link>
  );
}

function ImageViewer({ attachment }: { attachment: Attachment }) {
  return (
    <img
      src={attachment.display_url ?? undefined}
      alt={attachment.filename}
      className="bg-aijiro max-h-[65dvh] w-full rounded-md object-contain"
    />
  );
}

function VideoViewer({ attachment }: { attachment: Attachment }) {
  return (
    // biome-ignore lint/a11y/useMediaCaption: 利用者が上げた動画で、字幕のファイルはない
    <video
      src={attachment.display_url ?? undefined}
      controls
      playsInline
      preload="metadata"
      className="bg-kachi max-h-[65dvh] w-full rounded-md"
    />
  );
}

function MediaTile({ attachment }: { attachment: Attachment }) {
  const isVideo = attachment.kind === "video";
  return (
    <DialogTrigger>
      <Button
        variant="tile"
        size="tile"
        aria-label={isVideo ? `${attachment.filename} を再生` : `${attachment.filename} を拡大`}
      >
        <Thumbnail attachment={attachment} />
        <KindBadge attachment={attachment} />
      </Button>
      <Dialog title={attachment.filename} size="lg">
        <div className="space-y-4">
          {isVideo ? (
            <VideoViewer attachment={attachment} />
          ) : (
            <ImageViewer attachment={attachment} />
          )}
          <div className="flex justify-end">
            <SaveLink attachment={attachment} />
          </div>
        </div>
      </Dialog>
    </DialogTrigger>
  );
}

// PDF は押すと保存する
function PdfTile({ attachment }: { attachment: Attachment }) {
  return (
    <Link
      variant="tile"
      href={attachment.file_url ?? undefined}
      download={attachment.filename}
      aria-label={`${attachment.filename} を保存`}
    >
      <Thumbnail attachment={attachment} />
      <KindBadge attachment={attachment} />
    </Link>
  );
}

function ShownAttachment({ attachment }: { attachment: Attachment }) {
  return attachment.kind === "pdf" ? (
    <PdfTile attachment={attachment} />
  ) : (
    <MediaTile attachment={attachment} />
  );
}

function StatusCard({
  attachment,
  tone,
  icon,
  status,
  busy = false,
  children,
}: {
  attachment: Attachment;
  tone: "normal" | "error";
  icon: ReactNode;
  status: string;
  busy?: boolean;
  children?: ReactNode;
}) {
  const toneClass =
    tone === "error" ? "border-akane/30 bg-akane-wash text-akane" : "border-rule bg-paper";
  return (
    <div
      aria-busy={busy}
      className={`flex w-60 max-w-full items-center gap-2.5 rounded-lg border px-3 py-2 ${toneClass}`}
    >
      <span className={tone === "error" ? "text-akane" : "text-nezumi"}>{icon}</span>
      <span className="min-w-0 flex-1 space-y-1">
        <span className="text-sumi block truncate text-[0.8125rem] font-semibold">
          {attachment.filename}
        </span>
        <span className={`block text-xs ${tone === "error" ? "text-akane" : "text-nezumi"}`}>
          {status}
        </span>
        {children}
      </span>
    </div>
  );
}

function PendingAttachment({ attachment }: { attachment: Attachment }) {
  const progress = useUploadProgress(attachment.id);
  const icon = (
    <LoaderCircle
      aria-hidden="true"
      data-icon="loading"
      className="size-5 animate-spin motion-reduce:animate-none"
    />
  );
  if (progress === undefined) {
    return <StatusCard attachment={attachment} tone="normal" icon={icon} status="処理中" busy />;
  }
  return (
    <StatusCard
      attachment={attachment}
      tone="normal"
      icon={icon}
      status={`アップロード中（${formatFileSize(attachment.size)}）`}
      busy
    >
      <ProgressBar label={`${attachment.filename} のアップロード`} value={progress} />
    </StatusCard>
  );
}

function AttachmentItem({ attachment }: { attachment: Attachment }) {
  const failedIcon = <FileX aria-hidden="true" data-icon="failed" className="size-5" />;
  const view = viewOf(attachment);
  switch (view) {
    case "shown":
      return <ShownAttachment attachment={attachment} />;
    case "pending":
      return <PendingAttachment attachment={attachment} />;
    case "failed":
      return (
        <StatusCard
          attachment={attachment}
          tone="error"
          icon={failedIcon}
          status="送信か処理に失敗しました"
        />
      );
    case "infected":
      return (
        <StatusCard
          attachment={attachment}
          tone="error"
          icon={failedIcon}
          status="危険なファイルとして検出されたため、表示できません"
        />
      );
    case "expired":
      return (
        <StatusCard
          attachment={attachment}
          tone="normal"
          icon={<KindIcon kind={attachment.kind} />}
          status="保存期間を過ぎたため表示できません"
        />
      );
  }
}

export function MessageAttachments({
  attachments,
  align,
}: {
  attachments: readonly Attachment[];
  align: "start" | "end";
}) {
  if (attachments.length === 0) {
    return null;
  }
  return (
    <ul
      aria-label="添付ファイル"
      className={`flex flex-wrap gap-2 ${align === "end" ? "justify-end" : "justify-start"}`}
    >
      {attachments.map((attachment) => (
        <li key={attachment.id} className="max-w-full">
          <AttachmentItem attachment={attachment} />
        </li>
      ))}
    </ul>
  );
}
