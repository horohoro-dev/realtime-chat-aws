import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button } from "./Button.tsx";

const COPIED_MESSAGE_MS = 2_000;

type CopyState = "idle" | "copied" | "failed";

// 利用者の ID と、それをクリップボードに写すボタン
export function PublicIdField({ publicId }: { publicId: string }) {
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
    <div>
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
    </div>
  );
}
