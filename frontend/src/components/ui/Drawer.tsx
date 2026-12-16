import { X } from "lucide-react";
import { type ReactNode, useEffect } from "react";
import {
  Button as AriaButton,
  Dialog as AriaDialog,
  Heading,
  Modal,
  ModalOverlay,
} from "react-aria-components";

// 引き出しを出すのは幅 1024px 未満だけ。開いたまま広げると、見えない引き出しが
// ほかの要素を操作できなくしたまま残るので、閉じる
const WIDE_SCREEN = "(min-width: 64rem)";

function CloseOnWideScreen({ close }: { close: () => void }) {
  useEffect(() => {
    const query = window.matchMedia(WIDE_SCREEN);
    if (query.matches) {
      close();
      return;
    }
    const handleChange = (event: MediaQueryListEvent) => {
      if (event.matches) {
        close();
      }
    };
    query.addEventListener("change", handleChange);
    return () => {
      query.removeEventListener("change", handleChange);
    };
  }, [close]);
  return null;
}

type DrawerProps = {
  title: string;
  // close を呼ぶと引き出しを閉じる。閉じるとフォーカスは開いたボタンに戻る
  children: (close: () => void) => ReactNode;
};

// 幅 1024px 未満で、左から出て上のバーの下をすべて覆う引き出し。「×」か Esc で閉じる。
// 重ねる層は画面全体を覆い、上のバー（高さ 3rem）は見せたまま押せないようにする
export function Drawer({ title, children }: DrawerProps) {
  return (
    <ModalOverlay className="fixed inset-0 z-40 pt-12 lg:hidden">
      <Modal className="entering:animate-drawer-in exiting:animate-drawer-out h-full w-full motion-reduce:animate-none">
        <AriaDialog className="bg-paper flex h-full flex-col outline-none">
          {({ close }) => (
            <>
              <CloseOnWideScreen close={close} />
              <div className="flex h-12 shrink-0 items-center justify-between gap-4 px-4">
                <Heading slot="title" className="text-kachi text-sm font-bold">
                  {title}
                </Heading>
                <AriaButton
                  slot="close"
                  aria-label="閉じる"
                  className="text-nezumi hover:bg-kamenozoki/70 hover:text-sumi focus-visible:outline-hanada -mr-2 inline-flex size-9 shrink-0 items-center justify-center rounded-md outline-offset-2 focus-visible:outline-2"
                >
                  <X aria-hidden="true" className="size-5" />
                </AriaButton>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">{children(close)}</div>
            </>
          )}
        </AriaDialog>
      </Modal>
    </ModalOverlay>
  );
}
