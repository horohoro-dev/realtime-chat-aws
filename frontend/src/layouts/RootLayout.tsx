import { LogOut } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { Outlet, useLocation } from "react-router";
import { useLogout, useMe } from "../api/queries/me.ts";
import type { components } from "../api/schema.d.ts";
import { LinkRouterProvider } from "../components/LinkRouterProvider.tsx";
import { Alert } from "../components/ui/Alert.tsx";
import { Avatar } from "../components/ui/Avatar.tsx";
import { Button } from "../components/ui/Button.tsx";
import { DialogTrigger } from "../components/ui/Dialog.tsx";
import { Link } from "../components/ui/Link.tsx";
import { RoomMark } from "../components/ui/RoomMark.tsx";
import { useAvatarMutations } from "../hooks/useAvatarMutations.ts";
import { DisplayNamePage } from "../pages/DisplayNamePage.tsx";
import { ProfileDialog } from "../pages/ProfileDialog.tsx";
import { RoomSidebarDrawer, RoomSidebarToggle } from "../pages/RoomSidebar.tsx";

type Me = components["schemas"]["Me"];

// ログインの入口。バックエンドが、環境に合ったログインの画面に飛ばす
function loginUrl(next: string) {
  return `/api/login/?next=${encodeURIComponent(next)}`;
}

function CenteredPanel({ children }: { children: ReactNode }) {
  return (
    <div className="flex h-full items-start justify-center overflow-y-auto px-4 pt-[14vh]">
      <div className="w-full max-w-sm">{children}</div>
    </div>
  );
}

function SignedOut() {
  const location = useLocation();
  return (
    <CenteredPanel>
      <div
        role="status"
        className="border-rule bg-paper space-y-4 rounded-xl border p-6 shadow-[0_1px_2px_oklch(0.23_0.045_266/0.06)]"
      >
        <RoomMark name="チ" />
        <div className="space-y-1.5">
          <p className="text-kachi text-lg font-bold">ログインが必要です</p>
          <p className="text-nezumi text-sm leading-relaxed">
            ルームの会話を読んだり送ったりするには、ログインしてください。
          </p>
        </div>
        <Link
          variant="primary"
          href={loginUrl(`${location.pathname}${location.search}${location.hash}`)}
        >
          ログインする
        </Link>
      </div>
    </CenteredPanel>
  );
}

function LogoutButton() {
  const logout = useLogout();

  function handlePress() {
    logout.mutate();
  }

  return (
    <div className="flex shrink-0 items-center gap-2">
      {logout.isError ? (
        <p role="alert" className="text-xs text-white">
          ログアウトできませんでした
        </p>
      ) : null}
      <Button
        variant="onDark"
        size="sm"
        isPending={logout.isPending || logout.isSuccess}
        onPress={handlePress}
      >
        <LogOut aria-hidden="true" className="size-4" />
        ログアウト
      </Button>
    </div>
  );
}

// me が undefined なら読み込み中か失敗、null なら未ログイン。display_name が null なら表示名を決める前
type RoomDrawer = {
  id: string;
  isOpen: boolean;
  toggle: () => void;
  close: () => void;
  toggleId: string;
};

function AppBar({ me, roomDrawer }: { me: Me | null | undefined; roomDrawer: RoomDrawer }) {
  const displayName = me?.display_name ?? null;
  const avatarMutations = useAvatarMutations();
  return (
    <div className="bg-kachi flex h-12 shrink-0 items-center justify-between gap-4 px-4 py-2 text-white">
      <div className="flex items-center gap-2">
        {displayName === null ? null : (
          <RoomSidebarToggle
            id={roomDrawer.toggleId}
            drawerId={roomDrawer.id}
            isOpen={roomDrawer.isOpen}
            onToggle={roomDrawer.toggle}
          />
        )}
        <h1 className="text-[0.9375rem] font-bold tracking-wide">
          <Link variant="brand" href="/">
            <RoomMark name="チ" size="sm" tone="onDark" />
            チャット
          </Link>
        </h1>
      </div>
      {me === undefined || me === null ? null : (
        <div className="flex min-w-0 items-center gap-3">
          {displayName === null ? null : (
            <DialogTrigger>
              <Button
                variant="account"
                size="account"
                aria-label={`プロフィール（${displayName} でログイン中）`}
              >
                <Avatar
                  displayName={displayName}
                  publicId={me.public_id}
                  avatarUrl={me.avatar_url}
                  size="sm"
                />
                <span className="sr-only min-w-0 sm:not-sr-only">
                  <span className="block truncate">{displayName} でログイン中</span>
                </span>
              </Button>
              <ProfileDialog
                me={{ ...me, display_name: displayName }}
                avatarMutations={avatarMutations}
              />
            </DialogTrigger>
          )}
          <LogoutButton />
        </div>
      )}
    </div>
  );
}

function Workspace() {
  const me = useMe();

  if (me.isPending) {
    return (
      <CenteredPanel>
        <p role="status" className="text-nezumi text-center text-sm">
          ログイン状態を確認しています…
        </p>
      </CenteredPanel>
    );
  }
  // 取り直しが失敗しても、前に取れた利用者の情報があれば画面を出したままにする
  if (me.data === undefined) {
    return (
      <CenteredPanel>
        <Alert tone="error">
          利用者の情報を読み込めませんでした。しばらくしてから、ページを再読み込みしてください。
        </Alert>
      </CenteredPanel>
    );
  }
  if (me.data === null) {
    return <SignedOut />;
  }
  if (me.data.display_name === null) {
    return <DisplayNamePage />;
  }
  return <Outlet context={me.data} />;
}

function SignedInBar({ roomDrawer }: { roomDrawer: RoomDrawer }) {
  const me = useMe();
  return (
    <>
      <AppBar me={me.data} roomDrawer={roomDrawer} />
      {roomDrawer.isOpen ? (
        <RoomSidebarDrawer id={roomDrawer.id} onClose={roomDrawer.close} />
      ) : null}
    </>
  );
}

// 狭い画面のルームの引き出しは、上のバーのボタンと、上のバーの下に出す引き出しの両方が開閉の状態を使う
function useRoomDrawer(): RoomDrawer {
  const id = useId();
  const toggleId = useId();
  const me = useMe();
  const [wantsOpen, setOpen] = useState(false);
  // 表示名のある利用者にだけ引き出しを出す。ログインが切れたら、開いたままでも閉じた扱いにする
  const isOpen =
    wantsOpen && me.data !== undefined && me.data !== null && me.data.display_name !== null;
  const shouldFocusToggle = useRef(false);
  // 閉じたら、引き出しの中にあったフォーカスを、開いたボタンに戻す。
  // 引き出しの中から開いたダイアログを閉じるのと同時に閉じると、そのダイアログが消えるまで
  // 上のバーは inert なので、画面に反映し終えてからフォーカスを移す
  function close() {
    shouldFocusToggle.current = true;
    setOpen(false);
  }
  useEffect(() => {
    if (!isOpen && shouldFocusToggle.current) {
      shouldFocusToggle.current = false;
      document.getElementById(toggleId)?.focus();
    }
  }, [isOpen, toggleId]);
  function toggle() {
    setOpen((open) => !open);
  }
  return { id, isOpen, toggle, close, toggleId };
}

export function RootLayout() {
  const roomDrawer = useRoomDrawer();
  return (
    <LinkRouterProvider>
      <div className="flex h-dvh flex-col">
        <SignedInBar roomDrawer={roomDrawer} />
        {/* 引き出しで覆っている間は、下の欄を押せず、フォーカスも読み上げも届かないようにする */}
        <main className="min-h-0 flex-1" inert={roomDrawer.isOpen}>
          <Workspace />
        </main>
      </div>
    </LinkRouterProvider>
  );
}
