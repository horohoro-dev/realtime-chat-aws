import { useState } from "react";

const dyes = [
  "bg-dye-ai",
  "bg-dye-akane",
  "bg-dye-moegi",
  "bg-dye-edomurasaki",
  "bg-dye-kakishibu",
  "bg-dye-asagi",
  "bg-dye-uguisu",
] as const;

const sizes = {
  sm: "size-6 text-[0.6875rem]",
  md: "size-9 text-sm",
  lg: "size-16 text-2xl sm:size-28 sm:text-4xl",
} as const;

type AvatarProps = {
  displayName: string;
  publicId: string;
  avatarUrl?: string | null;
  size?: keyof typeof sizes;
};

// 表示名は利用者が何度でも変えられるので、色は変わらない ID から決める。同じ ID はどの画面でも同じ色になる
function dyeOf(publicId: string) {
  const hash = Array.from(publicId).reduce(
    (sum, char) => (sum * 31 + (char.codePointAt(0) ?? 0)) % 1_000_003,
    7,
  );
  return dyes[hash % dyes.length] ?? dyes[0];
}

// 画像がない利用者は、表示名の頭文字を出す。画像の URL は署名付きで1時間で切れるので、
// 読めなかった URL では頭文字に戻す。画像の透明な部分には白を敷く。
// 名前はいつも隣に文字で出すので、印そのものは読み上げない
export function Avatar({ displayName, publicId, avatarUrl = null, size = "md" }: AvatarProps) {
  const [brokenUrl, setBrokenUrl] = useState<string | null>(null);
  const initial = Array.from(displayName)[0]?.toUpperCase() ?? "?";
  const imageUrl = avatarUrl === brokenUrl ? null : avatarUrl;
  return (
    <span
      aria-hidden="true"
      className={`relative inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full leading-none font-bold text-white select-none after:absolute after:inset-[2px] after:rounded-full after:border after:border-white/40 ${sizes[size]} ${imageUrl === null ? dyeOf(publicId) : "bg-white"}`}
    >
      {imageUrl === null ? (
        initial
      ) : (
        <img
          src={imageUrl}
          alt=""
          className="size-full object-cover"
          onError={() => {
            setBrokenUrl(imageUrl);
          }}
        />
      )}
    </span>
  );
}
