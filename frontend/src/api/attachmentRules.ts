import type { components } from "./schema.d.ts";

type ContentType = components["schemas"]["ContentTypeEnum"];
type AttachmentKind = components["schemas"]["KindEnum"];

const MB = 1024 * 1024;

// バックエンドの apps/rooms/attachments.py の CONTENT_TYPE_RULES と同じ決まり
const KIND_RULES: Record<AttachmentKind, { label: string; maxBytes: number; limit: string }> = {
  image: { label: "画像", maxBytes: 10 * MB, limit: "画像は 10 MB まで" },
  video: { label: "動画", maxBytes: 100 * MB, limit: "動画は 100 MB まで" },
  pdf: { label: "PDF", maxBytes: 20 * MB, limit: "PDF は 20 MB まで" },
};

const CONTENT_TYPE_KINDS: Record<ContentType, AttachmentKind> = {
  "image/jpeg": "image",
  "image/png": "image",
  "image/gif": "image",
  "image/webp": "image",
  "video/mp4": "video",
  "video/quicktime": "video",
  "application/pdf": "pdf",
};

export const ACCEPTED_CONTENT_TYPES = Object.keys(CONTENT_TYPE_KINDS);

export const MAX_ATTACHMENTS_PER_MESSAGE = 4;

// バックエンドがファイル名を DB に残せる長さ
const FILENAME_MAX_LENGTH = 255;

export type SelectedFile = {
  // 送信欄の並びの key と、外すときの目印にする
  id: string;
  file: File;
  contentType: ContentType;
  kind: AttachmentKind;
};

export type FileSelection = {
  added: SelectedFile[];
  errors: string[];
};

function isContentType(value: string): value is ContentType {
  return Object.hasOwn(CONTENT_TYPE_KINDS, value);
}

export function kindLabel(kind: AttachmentKind): string {
  return KIND_RULES[kind].label;
}

const sizeFormat = new Intl.NumberFormat("ja-JP", { maximumFractionDigits: 1 });

export function formatFileSize(bytes: number): string {
  if (bytes >= MB) {
    return `${sizeFormat.format(bytes / MB)} MB`;
  }
  return `${sizeFormat.format(Math.max(bytes / 1024, 0.1))} KB`;
}

type FileCheck = { ok: true; contentType: ContentType } | { ok: false; reason: string };

function checkFile(file: File): FileCheck {
  if (!isContentType(file.type)) {
    return {
      ok: false,
      reason: `${file.name}：この種類のファイルは添付できません。画像（JPEG、PNG、GIF、WebP）、動画（MP4、MOV）、PDF を選んでください。`,
    };
  }
  const rule = KIND_RULES[CONTENT_TYPE_KINDS[file.type]];
  if (file.size === 0) {
    return { ok: false, reason: `${file.name}：空のファイルは添付できません。` };
  }
  if (file.size > rule.maxBytes) {
    return {
      ok: false,
      reason: `${file.name}：${rule.limit}です（このファイルは ${formatFileSize(file.size)}）。`,
    };
  }
  // バックエンドはファイル名の長さを code point で数える
  const nameCodePoints = [...file.name];
  if (nameCodePoints.length > FILENAME_MAX_LENGTH) {
    return {
      ok: false,
      reason: `${nameCodePoints.slice(0, 40).join("")}…：ファイル名は ${FILENAME_MAX_LENGTH} 文字までです。`,
    };
  }
  return { ok: true, contentType: file.type };
}

// 選んだファイルを決まりで確かめる。合うものは、すでに並べたものと合わせて上限の数まで足す
export function selectFiles(
  current: readonly SelectedFile[],
  files: readonly File[],
  createId: () => string = () => crypto.randomUUID(),
): FileSelection {
  const checked = files.map((file) => ({ file, check: checkFile(file) }));
  const valid = checked.flatMap(({ file, check }) =>
    check.ok ? [{ file, contentType: check.contentType }] : [],
  );
  const room = Math.max(MAX_ATTACHMENTS_PER_MESSAGE - current.length, 0);
  const added = valid.slice(0, room).map(({ file, contentType }) => ({
    id: createId(),
    file,
    contentType,
    kind: CONTENT_TYPE_KINDS[contentType],
  }));
  const errors = [
    ...checked.flatMap(({ check }) => (check.ok ? [] : [check.reason])),
    ...valid
      .slice(room)
      .map(
        ({ file }) =>
          `${file.name}：添付は1つのメッセージに ${MAX_ATTACHMENTS_PER_MESSAGE} つまでです。`,
      ),
  ];
  return { added, errors };
}
