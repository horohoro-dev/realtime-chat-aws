# プロフィールの画面のissueの案

[プロフィールの画面](README.md)を作ると決めたときに登録するissueの案です。`.github/ISSUE_TEMPLATE/task.yml`の見出しに合わせてあり、`/tasks-to-issues`でそのまま登録できます。

登録の前に、[README.md](README.md)の内容を`docs/design/`の設計文書（例：`docs/design/profile.md`）に移し、3.1の「Step Functionsを使わない理由」をADRに書きます。issueの「参照する設計文書」は、移した先の章に書き換えます。

| 順 | 題名 | 依存 |
|---|---|---|
| A | プロフィール画像を作るLambda（avatar-image）とECRのリポジトリを足す | なし |
| B | プロフィール画像のLambda、S3、権限をstgとprdに足す | Aと、Aの後の人の作業 |
| C | プロフィール画像のAPIを足す | [IDと表示名](../user-id/issues.md)のA |
| D | プロフィールの画面を作る | Cと、[IDと表示名](../user-id/issues.md)のB |
| E | stgとprdでプロフィール画像を確かめる（人の作業） | B、D |

AとCは並べて進められます。CとDは、Bがなくても手元のテストで進められます（S3とLambdaはStubberで置き換える）。

Lambdaの関数は、Terraformが作るときにECRにイメージがなければ作れません（`infra/modules/aws/lambda/main.tf`の`data "aws_ecr_image" "initial"`）。このため、AでECRのリポジトリを作ってapplyした後、Bの前に、人が最初のイメージを登録します。

```bash
cd backend/ops/step-functions/avatar-image && make release-image ENV=stg
```

prdも、mainに入れてapplyした後に`ENV=prd`で同じことをします。

---

## A. プロフィール画像を作るLambda（avatar-image）とECRのリポジトリを足す

### 背景

プロフィール画像は、元の画像の中央を正方形に切り、256 pxのWebPにする。添付の画像のLambdaとは出力が違うので、別の関数にする。

### 要件

- `backend/ops/step-functions/avatar-image/`を作る。`compress-image/`と同じく、`Dockerfile`、`Makefile`、`pyproject.toml`、`uv.lock`、コード、`tests/`を置く。
- 画像の変換（S3に触らない）：向きをEXIFのとおりに直し、中央を正方形に切り、256×256 pxのWebP（品質80）にする。短い辺が256 pxより小さいときは大きくしない。メタデータを持ち越さない。GIFとアニメーションのWebPは1コマ目。読めない画像と、受けない形式は`UnreadableFileError`。開き方は`compress-image/images.py`と同じにする。
- ハンドラー：入力`{"key": "avatar-uploads/<利用者の主キー>/<画像の id>"}`を受け、`avatars/<利用者の主キー>/<画像の id>.webp`に置き、`{"key": "<置いたキー>"}`を返す。キーの形が違えば`ValueError`。成功しても失敗しても、最後に元のファイルを消す。
- バケットの名前は環境変数`ATTACHMENTS_BUCKET`から読む。
- `.github/workflows/ci.yml`の`step-functions`のジョブの`matrix.function`に`avatar-image`を足す。
- `infra/stg/variables.tf`と`infra/prd/variables.tf`の`ecr.step_functions`に`avatar-image`を足し、ECRのリポジトリだけを作る。Lambdaの関数はBで作る。リストを足すと関数やロールも作られる作りなら、関数を作らない形に分ける。
- `THIRD_PARTY_NOTICES.md`：新しい依存があれば足す。

### 完了要件

- [ ] 横長、縦長、正方形、256 pxより小さい画像で、出力が正方形で、長さが256 pxか元の短い辺になるテストがある
- [ ] EXIFの向きが反映され、出力にEXIFが残らないテストがある
- [ ] 壊れたファイルで`UnreadableFileError`になるテストがある
- [ ] 成功と失敗のどちらでも元のファイルを消すテストがある（S3はStubber）
- [ ] `make -C backend/ops/step-functions/avatar-image lint test`と`make build-image ENV=stg`が通る
- [ ] `make lint-infra`が通り、PRにstgのplanの要約（ECRのリポジトリが1つ増えるだけ）を書く

### 対象外

- Lambdaの関数、権限、S3の設定（B）
- デプロイのワークフローへの追加（B。関数がないと`update-function-code`が失敗するため）

### 依存するissue

なし

### 参照する設計文書

- docs/ideas/profile/README.mdの2、3.5

---

## B. プロフィール画像のLambda、S3、権限をstgとprdに足す

### 背景

Aのイメージを使うLambdaの関数と、プロフィール画像のS3の置き場所、検査、権限を作る。

### 要件

- `infra/modules/aws/lambda/main.tf`の`processing_functions`に`avatar-image`（メモリ1024 MB、時間の上限30秒、`/tmp` 512 MB、VPCの外）を足す。実行ロールは専用のもの（`rc-avatar-image-<env>`）にする。
- 実行ロール：`avatar-uploads/*`の`s3:GetObject`と`s3:DeleteObject`、`avatars/*`の`s3:PutObject`、この関数のロググループへの書き込みだけを許す。
- `infra/stg/variables.tf`と`infra/prd/variables.tf`：
  - `attachments.scan_prefixes`に`avatar-uploads/`を足す（GuardDutyの保護の計画、バケットのポリシー、EventBridgeのルール、GuardDutyのロールに広がる）。
  - ライフサイクルの`"attachments/" = 1`の並びに`"avatar-uploads/" = 1`を足す。`avatars/`には期限を付けない。
- ECSのタスクロールに、README.mdの3.8の権限を足す。
- `backend/ecspresso/api/stg/ecs-task-def.json`と`backend/ecspresso/api/prd/ecs-task-def.json`に、環境変数`AVATAR_FUNCTION_NAME`（`rc-avatar-image-<env>`）を足す。
- `.github/workflows/deploy-step-functions-stg.yml`と`deploy-step-functions-prd.yml`の`matrix.function`に`avatar-image`を足す。
- `docs/design/architecture.md`に、プロフィール画像の経路を足す。

### 完了要件

- [ ] `make lint-infra`が通る
- [ ] PRにstgのplanの要約を書き、消すリソースがないことと、バケットのポリシーとGuardDutyの保護の計画が変更（作り直しでない）であることを書く
- [ ] マージの後に人がstgをapplyし、`aws lambda invoke`で、検査を通った画像のキーを渡すと`avatars/`にWebPができることを確かめる

### 対象外

- APIと画面（C、D）

### 依存するissue

A（Aをapplyし、最初のイメージを登録した後にapplyする）

### 参照する設計文書

- docs/ideas/profile/README.mdの3.5、3.7、3.8

---

## C. プロフィール画像のAPIを足す

### 背景

画面がプロフィール画像を上げ、検査と処理の結果を受け取り、画像を外せるようにする。

### 要件

- `backend/apps/accounts/models.py`：`Avatar`（README.mdの3.4）を足し、`User`に`avatar`（`Avatar`への外部キー、`null=True`、`on_delete=SET_NULL`）を足す。マイグレーションを作る。
- 設定`AVATAR_FUNCTION_NAME`を`backend/config/settings/deployed.py`で環境変数から読む。`ATTACHMENTS_BUCKET`と`AVATAR_FUNCTION_NAME`の両方があるときだけ、画像を変えられる。
- `GET /api/me/`、`PATCH /api/me/`：`avatar_url`と`avatar_enabled`を足す。
- `UserSerializer`：`avatar_url`を足す。署名付きGETは`apps.rooms.attachments.presigned_get`と同じ作り方にする。
- `POST /api/me/avatar/`、`POST /api/me/avatar/<id>/complete/`、`DELETE /api/me/avatar/`をREADME.mdの4.2〜4.4のとおりに作る。
- 回数の上限：その利用者の、1時間以内に作った`Avatar`が10以上なら429。
- 時間切れ：README.mdの3.4の時間を過ぎた`uploading`、`scanning`、`processing`は、完了のAPIが`failed`にしてから扱う。
- Lambdaの呼び出し：`RequestResponse`、boto3の再試行0回、読み取りの待ち時間40秒。応答に`FunctionError`があれば`failed`。呼び出しの間はDBのロックを持たない。
- 古い画像を消すのに失敗したら、ログに残して先へ進む。
- 検査の結果の内部のAPI（`backend/apps/rooms/`の`scan-results`）：キーが`avatar-uploads/`で始まるものを、README.mdの4.5のとおりに記録する。
- `make api`でAPI定義と画面の型を作り直す。

### 完了要件

- [ ] 4.3の表の行ごとに、状態と応答を確かめるテストがある（S3とLambdaはStubber）
- [ ] 2つの完了の呼び出しが続けて来ても、Lambdaを1回だけ呼ぶテストがある
- [ ] ほかの人の`Avatar`の完了が404になるテストがある
- [ ] 6 MB、`image/svg+xml`、11回目の開始が、それぞれ400、400、429になるテストがある
- [ ] 画像を替えたときと外したときに、古い画像を消すテストがある
- [ ] `avatar-uploads/`の検査の結果が記録され、`attachments/`の検査の結果の扱いが変わらないテストがある
- [ ] `make lint`と`make test`が通る

### 対象外

- 画面（D）
- 画像の変更をWebSocketで配ること

### 依存するissue

[IDと表示名](../user-id/issues.md)のA

### 参照する設計文書

- docs/ideas/profile/README.mdの3、4

---

## D. プロフィールの画面を作る

### 背景

表示名の変更、IDのコピー、プロフィール画像の変更を、1つの画面で行えるようにする。

### 要件

- `frontend/src/pages/ProfilePage.tsx`を作り、`frontend/src/routes.ts`に`profile`を足す。
- 上の帯（`frontend/src/layouts/RootLayout.tsx`）の自分の`Avatar`と表示名を、`/profile`へのリンクにする。
- 画面の中身はREADME.mdの5のとおり（表示名の欄、IDとコピーのボタン、画像の変更と外す操作）。
- 画像の変更：`POST /api/me/avatar/` → S3への署名付きPOST（`frontend/src/api/s3Upload.ts`を使う）→ 完了のAPIを、202の間は2秒ごとに、最長2分呼び直す。
- `frontend/src/components/ui/Avatar.tsx`：`avatarUrl`を受け、あれば画像を出す。画像を読めなければ頭文字と色に戻す。大きさ`lg`を足す。
- メッセージ、メンバーの一覧、上の帯の`Avatar`に`avatar_url`を渡す。
- `.claude/rules/frontend.md`と`docs/development/frontend-rules.md`の決まりに従う。

### 完了要件

- [ ] 表示名を保存すると`PATCH /api/me/`を送り、上の帯の名前が変わるテストがある
- [ ] コピーのボタンで`navigator.clipboard.writeText`にIDが渡り、「コピーしました」が出るテストがある
- [ ] 画像の変更で、202の後に200の`ready`を受けると画像が替わり、`failed`を受けると`Alert`が出るテストがある
- [ ] `avatar_enabled`がfalseのとき、画像のボタンが出ないテストがある
- [ ] `Avatar`の画像を読めないときに頭文字に戻るテストがある
- [ ] `make lint`、`make test`、`make e2e`が通る

### 対象外

- ほかの利用者のプロフィールの画面
- 切り抜きの範囲を選ぶこと

### 依存するissue

C、[IDと表示名](../user-id/issues.md)のB

### 参照する設計文書

- docs/ideas/profile/README.mdの4、5

---

## E. stgとprdでプロフィール画像を確かめる（人の作業）

### 背景

GuardDutyの検査、Lambda、署名付きURLの流れは、本物のAWSでしか確かめられない。

### 要件

- stgとprdの画面で、次を確かめ、結果をこのissueに書く。
  - JPEG（縦長の写真）、PNG、GIFを設定し、プロフィールの画面と、別のブラウザのメンバーの一覧に正方形の画像が出る
  - 拡張子を`.png`にしたテキストのファイルで、「画像を変えられませんでした」が出る
  - 画像を外すと、頭文字と色に戻り、S3の`avatars/`から古い画像が消える
  - 画像を選んでから出るまでの時間（検査とLambdaの時間）
- 作業計画の、このStepの完了条件を満たしたことを書く。

### 完了要件

- [ ] 上の結果が、stgとprdの両方についてissueに書いてある

### 対象外

- 自動のテスト

### 依存するissue

B、D

### 参照する設計文書

- docs/ideas/profile/README.mdの3
