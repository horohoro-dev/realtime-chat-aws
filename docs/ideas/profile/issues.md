# プロフィールの画面の issue の案

[プロフィールの画面](README.md)を作ると決めたときに登録する issue の案です。`.github/ISSUE_TEMPLATE/task.yml` の見出しに合わせてあり、`/tasks-to-issues` でそのまま登録できます。

登録の前に、[README.md](README.md) の内容を `docs/design/` の設計文書（例：`docs/design/profile.md`）に移し、3.1 の「Step Functions を使わない理由」を ADR に書きます。issue の「参照する設計文書」は、移した先の章に書き換えます。

| 順 | 題名 | 依存 |
|---|---|---|
| A | プロフィール画像を作る Lambda（avatar-image）と ECR のリポジトリを足す | なし |
| B | プロフィール画像の Lambda、S3、権限を stg と prd に足す | A と、A の後の人の作業 |
| C | プロフィール画像の API を足す | [ID と表示名](../user-id/issues.md)の A |
| D | プロフィールの画面を作る | C と、[ID と表示名](../user-id/issues.md)の B |
| E | stg と prd でプロフィール画像を確かめる（人の作業） | B、D |

A と C は並べて進められます。C と D は、B がなくても手元のテストで進められます（S3 と Lambda は Stubber で置き換える）。

Lambda の関数は、Terraform が作るときに ECR にイメージがなければ作れません（`infra/modules/aws/lambda/main.tf` の `data "aws_ecr_image" "initial"`）。このため、A で ECR のリポジトリを作って apply した後、B の前に、人が最初のイメージを登録します。

```bash
cd backend/ops/step-functions/avatar-image && make release-image ENV=stg
```

prd も、main に入れて apply した後に `ENV=prd` で同じことをします。

---

## A. プロフィール画像を作る Lambda（avatar-image）と ECR のリポジトリを足す

### 背景

プロフィール画像は、元の画像の中央を正方形に切り、256 px の WebP にする。添付の画像の Lambda とは出力が違うので、別の関数にする。

### 要件

- `backend/ops/step-functions/avatar-image/` を作る。`compress-image/` と同じく、`Dockerfile`、`Makefile`、`pyproject.toml`、`uv.lock`、コード、`tests/` を置く。
- 画像の変換（S3 に触らない）：向きを EXIF のとおりに直し、中央を正方形に切り、256×256 px の WebP（品質 80）にする。短い辺が 256 px より小さいときは大きくしない。メタデータを持ち越さない。GIF とアニメーションの WebP は1コマ目。読めない画像と、受けない形式は `UnreadableFileError`。開き方は `compress-image/images.py` と同じにする。
- ハンドラー：入力 `{"key": "avatar-uploads/<利用者の主キー>/<画像の id>"}` を受け、`avatars/<利用者の主キー>/<画像の id>.webp` に置き、`{"key": "<置いたキー>"}` を返す。キーの形が違えば `ValueError`。成功しても失敗しても、最後に元のファイルを消す。
- バケットの名前は環境変数 `ATTACHMENTS_BUCKET` から読む。
- `.github/workflows/ci.yml` の `step-functions` のジョブの `matrix.function` に `avatar-image` を足す。
- `infra/stg/variables.tf` と `infra/prd/variables.tf` の `ecr.step_functions` に `avatar-image` を足し、ECR のリポジトリだけを作る。Lambda の関数は B で作る。リストを足すと関数やロールも作られる作りなら、関数を作らない形に分ける。
- `THIRD_PARTY_NOTICES.md`：新しい依存があれば足す。

### 完了要件

- [ ] 横長、縦長、正方形、256 px より小さい画像で、出力が正方形で、長さが 256 px か元の短い辺になるテストがある
- [ ] EXIF の向きが反映され、出力に EXIF が残らないテストがある
- [ ] 壊れたファイルで `UnreadableFileError` になるテストがある
- [ ] 成功と失敗のどちらでも元のファイルを消すテストがある（S3 は Stubber）
- [ ] `make -C backend/ops/step-functions/avatar-image lint test` と `make build-image ENV=stg` が通る
- [ ] `make lint-infra` が通り、PR に stg の plan の要約（ECR のリポジトリが1つ増えるだけ）を書く

### 対象外

- Lambda の関数、権限、S3 の設定（B）
- デプロイのワークフローへの追加（B。関数がないと `update-function-code` が失敗するため）

### 依存する issue

なし

### 参照する設計文書

- docs/ideas/profile/README.md の 2、3.5

---

## B. プロフィール画像の Lambda、S3、権限を stg と prd に足す

### 背景

A のイメージを使う Lambda の関数と、プロフィール画像の S3 の置き場所、検査、権限を作る。

### 要件

- `infra/modules/aws/lambda/main.tf` の `processing_functions` に `avatar-image`（メモリ 1024 MB、時間の上限 30 秒、`/tmp` 512 MB、VPC の外）を足す。実行ロールは専用のもの（`rc-avatar-image-<env>`）にする。
- 実行ロール：`avatar-uploads/*` の `s3:GetObject` と `s3:DeleteObject`、`avatars/*` の `s3:PutObject`、この関数のロググループへの書き込みだけを許す。
- `infra/stg/variables.tf` と `infra/prd/variables.tf`：
  - `attachments.scan_prefixes` に `avatar-uploads/` を足す（GuardDuty の保護の計画、バケットのポリシー、EventBridge のルール、GuardDuty のロールに広がる）。
  - ライフサイクルの `"attachments/" = 1` の並びに `"avatar-uploads/" = 1` を足す。`avatars/` には期限を付けない。
- ECS のタスクロールに、README.md の 3.8 の権限を足す。
- `backend/ecspresso/api/stg/ecs-task-def.json` と `backend/ecspresso/api/prd/ecs-task-def.json` に、環境変数 `AVATAR_FUNCTION_NAME`（`rc-avatar-image-<env>`）を足す。
- `.github/workflows/deploy-step-functions-stg.yml` と `deploy-step-functions-prd.yml` の `matrix.function` に `avatar-image` を足す。
- `docs/design/architecture.md` に、プロフィール画像の経路を足す。

### 完了要件

- [ ] `make lint-infra` が通る
- [ ] PR に stg の plan の要約を書き、消すリソースがないことと、バケットのポリシーと GuardDuty の保護の計画が変更（作り直しでない）であることを書く
- [ ] マージの後に人が stg を apply し、`aws lambda invoke` で、検査を通った画像のキーを渡すと `avatars/` に WebP ができることを確かめる

### 対象外

- API と画面（C、D）

### 依存する issue

A（A を apply し、最初のイメージを登録した後に apply する）

### 参照する設計文書

- docs/ideas/profile/README.md の 3.5、3.7、3.8

---

## C. プロフィール画像の API を足す

### 背景

画面がプロフィール画像を上げ、検査と処理の結果を受け取り、画像を外せるようにする。

### 要件

- `backend/apps/accounts/models.py`：`Avatar`（README.md の 3.4）を足し、`User` に `avatar`（`Avatar` への外部キー、`null=True`、`on_delete=SET_NULL`）を足す。マイグレーションを作る。
- 設定 `AVATAR_FUNCTION_NAME` を `backend/config/settings/deployed.py` で環境変数から読む。`ATTACHMENTS_BUCKET` と `AVATAR_FUNCTION_NAME` の両方があるときだけ、画像を変えられる。
- `GET /api/me/`、`PATCH /api/me/`：`avatar_url` と `avatar_enabled` を足す。
- `UserSerializer`：`avatar_url` を足す。署名付き GET は `apps.rooms.attachments.presigned_get` と同じ作り方にする。
- `POST /api/me/avatar/`、`POST /api/me/avatar/<id>/complete/`、`DELETE /api/me/avatar/` を README.md の 4.2〜4.4 のとおりに作る。
- 回数の上限：その利用者の、1時間以内に作った `Avatar` が10以上なら 429。
- 時間切れ：README.md の 3.4 の時間を過ぎた `uploading`、`scanning`、`processing` は、完了の API が `failed` にしてから扱う。
- Lambda の呼び出し：`RequestResponse`、boto3 の再試行0回、読み取りの待ち時間40秒。応答に `FunctionError` があれば `failed`。呼び出しの間は DB のロックを持たない。
- 古い画像を消すのに失敗したら、ログに残して先へ進む。
- 検査の結果の内部の API（`backend/apps/rooms/` の `scan-results`）：キーが `avatar-uploads/` で始まるものを、README.md の 4.5 のとおりに記録する。
- `make api` で API 定義と画面の型を作り直す。

### 完了要件

- [ ] 4.3 の表の行ごとに、状態と応答を確かめるテストがある（S3 と Lambda は Stubber）
- [ ] 2つの完了の呼び出しが続けて来ても、Lambda を1回だけ呼ぶテストがある
- [ ] ほかの人の `Avatar` の完了が 404 になるテストがある
- [ ] 6 MB、`image/svg+xml`、11回目の開始が、それぞれ 400、400、429 になるテストがある
- [ ] 画像を替えたときと外したときに、古い画像を消すテストがある
- [ ] `avatar-uploads/` の検査の結果が記録され、`attachments/` の検査の結果の扱いが変わらないテストがある
- [ ] `make lint` と `make test` が通る

### 対象外

- 画面（D）
- 画像の変更を WebSocket で配ること

### 依存する issue

[ID と表示名](../user-id/issues.md)の A

### 参照する設計文書

- docs/ideas/profile/README.md の 3、4

---

## D. プロフィールの画面を作る

### 背景

表示名の変更、ID のコピー、プロフィール画像の変更を、1つの画面で行えるようにする。

### 要件

- `frontend/src/pages/ProfilePage.tsx` を作り、`frontend/src/routes.ts` に `profile` を足す。
- 上の帯（`frontend/src/layouts/RootLayout.tsx`）の自分の `Avatar` と表示名を、`/profile` へのリンクにする。
- 画面の中身は README.md の 5 のとおり（表示名の欄、ID とコピーのボタン、画像の変更と外す操作）。
- 画像の変更：`POST /api/me/avatar/` → S3 への署名付き POST（`frontend/src/api/s3Upload.ts` を使う）→ 完了の API を、202 の間は2秒ごとに、最長2分呼び直す。
- `frontend/src/components/ui/Avatar.tsx`：`avatarUrl` を受け、あれば画像を出す。画像を読めなければ頭文字と色に戻す。大きさ `lg` を足す。
- メッセージ、メンバーの一覧、上の帯の `Avatar` に `avatar_url` を渡す。
- `.claude/rules/frontend.md` と `docs/development/frontend-rules.md` の決まりに従う。

### 完了要件

- [ ] 表示名を保存すると `PATCH /api/me/` を送り、上の帯の名前が変わるテストがある
- [ ] コピーのボタンで `navigator.clipboard.writeText` に ID が渡り、「コピーしました」が出るテストがある
- [ ] 画像の変更で、202 の後に 200 の `ready` を受けると画像が替わり、`failed` を受けると `Alert` が出るテストがある
- [ ] `avatar_enabled` が false のとき、画像のボタンが出ないテストがある
- [ ] `Avatar` の画像を読めないときに頭文字に戻るテストがある
- [ ] `make lint`、`make test`、`make e2e` が通る

### 対象外

- ほかの利用者のプロフィールの画面
- 切り抜きの範囲を選ぶこと

### 依存する issue

C、[ID と表示名](../user-id/issues.md)の B

### 参照する設計文書

- docs/ideas/profile/README.md の 4、5

---

## E. stg と prd でプロフィール画像を確かめる（人の作業）

### 背景

GuardDuty の検査、Lambda、署名付き URL の流れは、本物の AWS でしか確かめられない。

### 要件

- stg と prd の画面で、次を確かめ、結果をこの issue に書く。
  - JPEG（縦長の写真）、PNG、GIF を設定し、プロフィールの画面と、別のブラウザのメンバーの一覧に正方形の画像が出る
  - 拡張子を `.png` にしたテキストのファイルで、「画像を変えられませんでした」が出る
  - 画像を外すと、頭文字と色に戻り、S3 の `avatars/` から古い画像が消える
  - 画像を選んでから出るまでの時間（検査と Lambda の時間）
- 作業計画の、この Step の完了条件を満たしたことを書く。

### 完了要件

- [ ] 上の結果が、stg と prd の両方について issue に書いてある

### 対象外

- 自動のテスト

### 依存する issue

B、D

### 参照する設計文書

- docs/ideas/profile/README.md の 3
