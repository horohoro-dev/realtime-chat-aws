import { Plus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { useCreateRoom } from "../api/queries/rooms.ts";
import { Alert } from "../components/ui/Alert.tsx";
import { Button } from "../components/ui/Button.tsx";
import { Dialog, DialogTrigger } from "../components/ui/Dialog.tsx";
import { Form } from "../components/ui/Form.tsx";
import { TextField } from "../components/ui/TextField.tsx";
import { useSubmitLock } from "../hooks/useSubmitLock.ts";

type RoomCreateFormProps = {
  close: () => void;
  onCreated?: () => void;
};

function RoomCreateForm({ close, onCreated }: RoomCreateFormProps) {
  const navigate = useNavigate();
  const createRoom = useCreateRoom();
  const submitLock = useSubmitLock();
  const [name, setName] = useState("");
  const validationErrors =
    createRoom.data?.status === "invalid" && createRoom.variables?.name === name
      ? createRoom.data.errors
      : {};

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // React Aria の Button は isPending の間 submit を止めるが、入力欄での Enter による送信は止めない
    if (!submitLock.acquire()) {
      return;
    }
    createRoom.mutate(
      { name },
      {
        // 作成に成功したら、画面が移り終わるまで送信を止めたままにする
        onSuccess: async (result) => {
          if (result.status === "created") {
            await navigate(`/rooms/${result.room.id}`);
            close();
            onCreated?.();
          }
          submitLock.release();
        },
        onError: submitLock.release,
      },
    );
  }

  return (
    <div className="space-y-5">
      {createRoom.isError ? (
        <Alert tone="error">
          ルームを作成できませんでした。入力した名前は残っています。しばらくしてから、もう一度お試しください。
        </Alert>
      ) : null}
      <Form onSubmit={handleSubmit} validationErrors={validationErrors}>
        {/* 名前の文字数の上限はバックエンドだけが検査し、超えたら 400 の name の誤りで返る */}
        <TextField
          name="name"
          label="ルーム名"
          description="50文字まで。メンバー全員に表示されます。"
          placeholder="例：週次定例"
          value={name}
          onChange={setName}
          autoFocus
          isRequired
        />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onPress={close}>
            キャンセル
          </Button>
          <Button type="submit" isPending={createRoom.isPending}>
            ルームを作成
          </Button>
        </div>
      </Form>
    </div>
  );
}

type NewRoomButtonProps = {
  variant: "primary" | "quiet";
  // 作ったルームへ移り、ダイアログを閉じたあとに呼ぶ
  onCreated?: () => void;
};

// 押すとルームを作るダイアログを開く。作ると、作ったルームの画面へ移る
export function NewRoomButton({ variant, onCreated }: NewRoomButtonProps) {
  return (
    <DialogTrigger>
      <Button variant={variant} size={variant === "quiet" ? "sm" : "md"}>
        <Plus
          aria-hidden="true"
          className="size-4"
          strokeWidth={variant === "primary" ? 2.5 : undefined}
        />
        新しいルーム
      </Button>
      <Dialog
        title="新しいルーム"
        description="作ったあと、ルームの画面からメンバーを招待できます。"
      >
        {(close) => <RoomCreateForm close={close} onCreated={onCreated} />}
      </Dialog>
    </DialogTrigger>
  );
}
