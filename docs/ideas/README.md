# 今後つくるかもしれない機能

まだ[作業計画](../roadmap.md)の Step に入れていない機能の、案と下調べを置きます。issue もまだありません。

機能ごとにフォルダを分け、次の2つを置きます。

- `README.md`：どんな機能か、方式とその理由、決めたこと、作業計画のどこに入れるか
- `issues.md`：作ると決めたときに登録する issue の案。`.github/ISSUE_TEMPLATE/task.yml` の見出しに合わせてあり、`/tasks-to-issues` でそのまま登録できる

作ると決めたら、次のようにします。

- `README.md` の内容を `docs/design/` の設計文書に移し、選んだ方式の理由を [ADR](../adr/README.md) に書く
- 作業計画に Step か作業を足し、`issues.md` の案を issue にする
- 移し終えたフォルダは消す

## 一覧

状態の「方式は決定」は、方式と issue の分け方まで決め、すぐに issue にできるものです。「未定」は、作るかどうかも、方式の一部も決まっていないものです。

| フォルダ | 内容 | 状態 | 作業計画での置き場所の案 | 依存 |
|---|---|---|---|---|
| [terraform-ci/](terraform-ci/README.md) | CI で `terraform fmt -check` と tflint を動かす | 方式は決定 | Step 2（CI）の追加の作業 | なし |
| [user-id/](user-id/README.md) | サーバーが振る ID と、変えられる表示名に分け、招待を ID で行う | 方式は決定 | Step 6 の後の新しい Step | なし |
| [profile/](profile/README.md) | プロフィールの画面（表示名の変更、ID のコピー、プロフィール画像） | 方式は決定 | user-id の次の新しい Step | user-id、Step 6 の S3 と GuardDuty |
| [voice-input/](voice-input/README.md) | チャットの入力欄で、話した言葉を Amazon Transcribe のストリーミングで文字にする | 未定（6章に決まっていないことがある） | 未定 | なし |
