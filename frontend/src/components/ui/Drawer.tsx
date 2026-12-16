import { X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef } from "react";
import { Button as AriaButton } from "react-aria-components";

// 引き出しを出すのは幅 1024px 未満だけ。開いたまま広げると、見えない引き出しが
// その下の欄を操作できなくしたまま残るので、閉じる
const WIDE_SCREEN = "(min-width: 64rem)";

function useCloseOnWideScreen(onClose: () => void) {
  useEffect(() => {
    const query = window.matchMedia(WIDE_SCREEN);
    if (query.matches) {
      onClose();
      return;
    }
    const handleChange = (event: MediaQueryListEvent) => {
      if (event.matches) {
        onClose();
      }
    };
    query.addEventListener("change", handleChange);
    return () => {
      query.removeEventListener("change", handleChange);
    };
  }, [onClose]);
}

type DrawerProps = {
  // 開閉するボタンの aria-controls に渡す
  id: string;
  title: string;
  // 閉じるのは親。閉じたら、開いたボタンにフォーカスを戻すのも親が行う
  onClose: () => void;
  children: ReactNode;
};

// 幅 1024px 未満で、上のバー（高さ 3rem）の下を左から覆う引き出し。「×」か Esc で閉じる。
// 上のバーは覆わず、開いている間も押せる。覆われる下の欄を操作できなくするのは親が行う
export function Drawer({ id, title, onClose, children }: DrawerProps) {
  const headingId = useId();
  const panel = useRef<HTMLElement>(null);
  useCloseOnWideScreen(onClose);

  // 開いたら、読み上げとキーボードの操作が引き出しから始まるように、引き出しにフォーカスを移す
  useEffect(() => {
    panel.current?.focus();
  }, []);

  function handleKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape") {
      event.stopPropagation();
      onClose();
    }
  }

  return (
    <section
      ref={panel}
      id={id}
      role="dialog"
      aria-labelledby={headingId}
      tabIndex={-1}
      onKeyDown={handleKeyDown}
      className="bg-paper animate-drawer-in fixed inset-x-0 top-12 bottom-0 z-40 flex flex-col outline-none motion-reduce:animate-none lg:hidden"
    >
      <div className="flex h-12 shrink-0 items-center justify-between gap-4 px-4">
        <h2 id={headingId} className="text-kachi text-sm font-bold">
          {title}
        </h2>
        <AriaButton
          aria-label="閉じる"
          onPress={onClose}
          className="text-nezumi hover:bg-kamenozoki/70 hover:text-sumi focus-visible:outline-hanada -mr-2 inline-flex size-9 shrink-0 items-center justify-center rounded-md outline-offset-2 focus-visible:outline-2"
        >
          <X aria-hidden="true" className="size-5" />
        </AriaButton>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
    </section>
  );
}
