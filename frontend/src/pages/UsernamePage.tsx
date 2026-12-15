import { type FormEvent, useState } from "react";
import { useChooseUsername } from "../api/queries/me.ts";
import { Alert } from "../components/ui/Alert.tsx";
import { Button } from "../components/ui/Button.tsx";
import { Form } from "../components/ui/Form.tsx";
import { TextField } from "../components/ui/TextField.tsx";
import { useSubmitLock } from "../hooks/useSubmitLock.ts";

// 表示名を決めると useMe のキャッシュが書き換わり、RootLayout が元の画面を出す
export function UsernamePage() {
  const chooseUsername = useChooseUsername();
  const submitLock = useSubmitLock();
  const [username, setUsername] = useState("");
  const validationErrors =
    chooseUsername.data?.status === "invalid" && chooseUsername.variables?.display_name === username
      ? chooseUsername.data.errors
      : {};

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!submitLock.acquire()) {
      return;
    }
    chooseUsername.mutate({ display_name: username }, { onSettled: submitLock.release });
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-lg px-4 py-8 sm:py-10">
        <div className="border-rule bg-paper rounded-xl border p-5 shadow-[0_1px_2px_oklch(0.23_0.045_266/0.06)] sm:p-6">
          <h2 className="text-kachi text-xl font-bold">利用者名を決める</h2>
          <p className="text-nezumi mt-1.5 mb-6 text-sm leading-relaxed">
            ルームのメンバーに表示される名前です。
          </p>
          <div className="space-y-5">
            {chooseUsername.isError ? (
              <Alert tone="error">
                利用者名を保存できませんでした。入力した名前は残っています。しばらくしてから、もう一度お試しください。
              </Alert>
            ) : null}
            <Form onSubmit={handleSubmit} validationErrors={validationErrors}>
              {/* 長さと使える文字はバックエンドだけが検査し、合わなければ 400 の display_name の誤りで返る */}
              <TextField
                name="display_name"
                label="利用者名"
                description="30文字まで。ほかの人と同じ名前でもかまいません。"
                placeholder="例：taro"
                value={username}
                onChange={setUsername}
                isRequired
              />
              <div className="flex justify-end">
                <Button type="submit" isPending={chooseUsername.isPending}>
                  決める
                </Button>
              </div>
            </Form>
          </div>
        </div>
      </div>
    </div>
  );
}
