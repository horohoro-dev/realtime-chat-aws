import { Plus } from "lucide-react";
import { useId } from "react";
import { Navigate } from "react-router";
import { useRooms } from "../api/queries/rooms.ts";
import { Alert } from "../components/ui/Alert.tsx";
import { Link } from "../components/ui/Link.tsx";
import { PublicIdField } from "../components/ui/PublicIdField.tsx";
import { useSignedInUser } from "../hooks/useSignedInUser.ts";
import { readLastRoomId } from "../lastRoom.ts";
import { RoomSidebar } from "./RoomSidebar.tsx";

function NoRooms({ publicId }: { publicId: string }) {
  const headingId = useId();
  return (
    <section
      aria-labelledby={headingId}
      className="border-rule bg-paper space-y-5 rounded-xl border p-6"
    >
      <div className="space-y-1.5">
        <h2 id={headingId} className="text-kachi text-lg font-bold">
          まだルームがありません
        </h2>
        <p className="text-nezumi text-sm leading-relaxed">
          ルームを作るか、ほかの人にルームへ招待してもらいましょう。招待してもらうときは、次のIDを相手に伝えてください。
        </p>
      </div>
      <Link variant="primary" href="/rooms/new">
        <Plus aria-hidden="true" className="size-4" strokeWidth={2.5} />
        新しいルーム
      </Link>
      <PublicIdField publicId={publicId} />
    </section>
  );
}

// 最後に開いたルームがまだ一覧にあればそこへ、なければ一覧の先頭のルームへ移る。
// ルームが1つもないときは、ここに留まって案内を出す。
// キャッシュの一覧には、外されたルームや消えたルームが残っていることがあるので、取り直し終えてから移る
export function HomePage() {
  const me = useSignedInUser();
  const rooms = useRooms();

  if (rooms.data !== undefined && !rooms.isFetching) {
    const lastRoomId = readLastRoomId(me.public_id);
    const target = rooms.data.find((room) => room.id === lastRoomId) ?? rooms.data[0];
    if (target !== undefined) {
      return <Navigate to={`/rooms/${target.id}`} replace />;
    }
  }

  return (
    <div className="flex h-full">
      <RoomSidebar currentRoomId={null} />
      <div className="min-w-0 flex-1 overflow-y-auto">
        <div className="mx-auto w-full max-w-md px-4 pt-[12vh] pb-8">
          {rooms.isPending ? (
            <p role="status" className="text-nezumi text-center text-sm">
              ルームを読み込んでいます…
            </p>
          ) : null}
          {rooms.data === undefined && rooms.isError ? (
            <Alert tone="error">
              ルームの一覧を読み込めませんでした。しばらくしてから、ページを再読み込みしてください。
            </Alert>
          ) : null}
          {rooms.data === undefined ? null : <NoRooms publicId={me.public_id} />}
        </div>
      </div>
    </div>
  );
}
