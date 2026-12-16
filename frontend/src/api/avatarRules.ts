import { formatFileSize } from "./attachmentRules.ts";
import type { components } from "./schema.d.ts";

type AvatarContentType = components["schemas"]["AvatarContentTypeEnum"];

const AVATAR_CONTENT_TYPES: readonly AvatarContentType[] = [
  "image/jpeg",
  "image/png",
  "image/gif",
  "image/webp",
];

export const ACCEPTED_AVATAR_TYPES: readonly string[] = AVATAR_CONTENT_TYPES;

// バックエンドの apps/accounts/avatars.py の MAX_SIZE と同じ
const AVATAR_MAX_BYTES = 10 * 1024 * 1024;

export type AvatarFileCheck =
  | { ok: true; contentType: AvatarContentType }
  | { ok: false; reason: string };

function isAvatarContentType(value: string): value is AvatarContentType {
  return AVATAR_CONTENT_TYPES.some((type) => type === value);
}

export function checkAvatarFile(file: File): AvatarFileCheck {
  if (!isAvatarContentType(file.type)) {
    return {
      ok: false,
      reason: "この種類のファイルは使えません。JPEG、PNG、GIF、WebPの画像を選んでください。",
    };
  }
  if (file.size === 0) {
    return { ok: false, reason: "空のファイルは使えません。別の画像を選んでください。" };
  }
  if (file.size > AVATAR_MAX_BYTES) {
    return {
      ok: false,
      reason: `画像は10 MBまでです（このファイルは${formatFileSize(file.size)}）。`,
    };
  }
  return { ok: true, contentType: file.type };
}
