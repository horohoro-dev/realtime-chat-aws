# プロフィールの画面

- 状態：方式は決定、作業計画には未登録
- 下調べの日付：2026-12-15
- 作業の分け方：[issues.md](issues.md)
- 前提：[ID と表示名](../user-id/README.md)を先に作る

## 1. どんな機能か

自分のプロフィールの画面を作ります。この画面で次のことができます。

- 表示名を変える
- 自分の ID をコピーする（招待してもらうために、相手に渡す）
- プロフィール画像を変える、外す

プロフィール画像は、メッセージ、メンバーの一覧、上の帯の `Avatar` に出します。画像がない利用者は、今と同じく頭文字と色で出します。

作らないもの：

- ほかの利用者のプロフィールの画面
- 画像の切り抜きの範囲を利用者が選ぶこと（中央を自動で切る）
- 画像や表示名の変更を、ほかの人の画面に即時に配ること
- プロフィール画像の失敗の Slack への通知

## 2. プロフィール画像の決まり

| 項目 | 決まり |
|---|---|
| 受ける Content-Type | `image/jpeg`、`image/png`、`image/gif`、`image/webp`（添付の画像と同じ） |
| 大きさの上限 | 5 MB |
| 作る画像 | 向きを EXIF のとおりに直し、中央を正方形に切り、256×256 px の WebP（品質 80）にする。短い辺が 256 px より小さい画像は、正方形に切るだけで大きくしない。GIF とアニメーションの WebP は1コマ目 |
| メタデータ | 作る画像には持ち越さない（添付の画像と同じ） |
| 元のファイル | 利用者に渡さない。処理の後に消す |
| 回数の上限 | 1人あたり、1時間に10回まで画像の変更を始められる。DB の行の数で数える |

256 px は、今の `Avatar` の大きさ（最大の `md`）を、画素の密度が2倍の画面で出しても足りる大きさです。

## 3. 処理の仕組み

### 3.1 Step Functions を使わない理由

添付ファイルは Step Functions で処理しています（[ADR-0009](../../adr/0009-attachment-processing-step-functions.md)）。Step Functions を選んだのは、種類ごとの分岐、15分かかりうる動画の圧縮、複数の添付の並列の処理、失敗の Slack への通知が要るためです。

プロフィール画像には、このどれも要りません。

- 種類は画像だけで、分岐は検査の結果だけです。
- 処理は1枚の画像を縮めるだけで、数秒で終わります。
- 失敗は、画像を選んだ本人がその場で画面で見て、選び直せます。

このため、API が Lambda を直接呼び、結果をその場で受け取ります。

### 3.2 マルウェアの検査

元のファイルは、添付と同じく GuardDuty の S3 のマルウェア検査にかけ、脅威がないと分かってから Lambda で処理します。添付と同じバケットに、検査する接頭辞 `avatar-uploads/` を足します。

### 3.3 流れ

```
ブラウザ
  | 1. POST /api/me/avatar/（種類、大きさ）→ 署名付き POST を受け取る
  | 2. S3 に直接アップロード（avatar-uploads/<利用者の主キー>/<画像の id>）
  | 3. POST /api/me/avatar/<画像の id>/complete/ を、終わるまで2秒ごとに呼ぶ
  v
Django（ECS）
  - アップロードを確かめ、検査の結果を待つ
  - 検査の結果が NO_THREATS_FOUND なら、Lambda（rc-avatar-image-<env>）を同期で呼ぶ
  - 成功したら、利用者の画像を新しい画像に替え、古い画像を消す
  ^
  | 検査の結果（添付と同じ経路。GuardDuty → EventBridge → scan-result の Lambda → 内部向けの API）
S3（avatar-uploads/）
```

- 検査の結果を受ける内部の API（`POST /api/internal/attachments/scan-results/`）は、キーが `avatar-uploads/` で始まるとき、プロフィール画像の検査の結果として記録します。scan-result の Lambda は変えません。
- 処理を始めるのは、画面が呼ぶ完了の API だけです。検査の結果を受ける API は記録するだけで、Lambda を呼びません。scan-result の Lambda の読み取りの待ち時間は10秒なので、その中で画像の処理を待たせないためです。
- 画面は、完了の API が処理の終わりを返すまで、2秒ごとに呼び直します。2分たっても終わらなければ、画面は失敗として出します。
- 画面を閉じると、処理は始まりません。元のファイルは `avatar-uploads/` の1日のライフサイクルで消えます。

### 3.4 画像の状態

`apps.accounts` に `Avatar` を足します。

| 項目 | 型 | 中身 |
|---|---|---|
| `id` | UUID | 主キー。S3 のキーにも使う |
| `user` | User | 画像を上げた利用者 |
| `content_type` | 文字列 | 受けた Content-Type |
| `size` | 整数 | バイト数 |
| `status` | 文字列 | 下の表 |
| `scan_status` | 文字列 | GuardDuty の検査の結果。添付の `scan_status` と同じ値 |
| `created_at`、`updated_at` | 日時 | |

`User` に `avatar`（`Avatar` への外部キー、空を許す、`on_delete=SET_NULL`）を足し、今出している画像を指します。

| `status` | 意味 |
|---|---|
| `uploading` | 署名付き POST を渡した。アップロードの完了を待っている |
| `scanning` | アップロードを確かめた。検査の結果を待っている |
| `processing` | Lambda を呼んでいる |
| `ready` | 画像ができた |
| `infected` | GuardDuty が脅威を見つけた |
| `failed` | アップロード、検査、または画像の処理に失敗した |

- `uploading` のまま15分（署名付き POST の期限）、`scanning` のまま5分、`processing` のまま5分を過ぎたものは、API が `failed` として扱います。`processing` が残るのは、Lambda を呼んでいる途中で API のタスクが止まったときです。
- `infected` の元のファイルはすぐには消さず、`avatar-uploads/` の1日のライフサイクルで消します。バケットのポリシーが、脅威があると判定されたファイルの読み取りを拒むためです。

### 3.5 Lambda

| 項目 | 決まり |
|---|---|
| 名前 | `rc-avatar-image-<env>` |
| 置き場所 | `backend/ops/step-functions/avatar-image/` |
| 動く場所 | VPC の外 |
| メモリ、時間の上限 | 1024 MB、30 秒 |
| 入力 | `{"key": "avatar-uploads/<利用者の主キー>/<画像の id>"}` |
| 出力 | `{"key": "avatars/<利用者の主キー>/<画像の id>.webp"}` |
| 読めない画像 | `UnreadableFileError` を投げる（添付の画像と同じ） |
| 元のファイル | 成功しても失敗しても、最後に消す |
| 実行ロール | `avatar-uploads/` の読み取りと削除、`avatars/` への書き込み、ロググループへの書き込みだけ |

- Step Functions からは呼びませんが、`backend/ops/step-functions/` に置きます。Makefile の `STEP_FUNCTIONS`、CI の `step-functions` のジョブ、デプロイのワークフロー、Terraform の `ecr.step_functions` と `lambda` のモジュールが、このフォルダの下の関数をまとめて扱っているためです。
- 画像を開いて向きを直す処理は、`compress-image/images.py` と同じ書き方にします。フォルダごとに依存とイメージを持つ決まりなので、コードは写します。
- API は Lambda を同期で呼びます（`InvocationType` は `RequestResponse`）。boto3 の再試行は0回、読み取りの待ち時間は40秒にします。同じ画像を2回処理しないためです。

### 3.6 配信

- 画像は、添付のサムネイルと同じく、API が署名付き GET の URL（期限1時間）を作って返します。CloudFront は変えません。
- URL は API が返すたびに変わるので、ブラウザのキャッシュは効きにくくなります。画像は 10 KB 前後なので受け入れます。
- 画面を開いたまま1時間を過ぎると URL が切れます。`Avatar` は、画像を読めなかったときに頭文字と色の表示に戻します。

### 3.7 S3 のキーと設定

| 接頭辞 | 中身 | ライフサイクル | GuardDuty の検査 |
|---|---|---|---|
| `avatar-uploads/<利用者の主キー>/<画像の id>` | 元のファイル | 1日で消す | する |
| `avatars/<利用者の主キー>/<画像の id>.webp` | 作った画像 | 消さない | しない |

- 検査する接頭辞は `infra/stg/variables.tf` と `infra/prd/variables.tf` の `attachments.scan_prefixes` に足します。この値は、GuardDuty の保護の計画、バケットのポリシー（検査の前の読み取りを拒む文）、EventBridge のルール、GuardDuty のロールが使っています。
- `avatar-uploads/` のライフサイクルは、同じファイルの `"attachments/" = 1` の並びに足します。
- 古い画像は、新しい画像に替えたときと、画像を外したときに、API が消します。消すのに失敗したらログに残し、画像はそのまま残します。

### 3.8 ECS のタスクロールに足す権限

| 権限 | 対象 | 使う場面 |
|---|---|---|
| `s3:PutObject` | `avatar-uploads/*` | 署名付き POST |
| `s3:ListBucket`（接頭辞 `avatar-uploads/*`） | バケット | アップロードの確かめ（検査の前は `HeadObject` を拒まれるので、添付と同じく `ListObjectsV2` を使う） |
| `s3:GetObject` | `avatars/*` | 署名付き GET |
| `s3:DeleteObject` | `avatars/*` | 古い画像を消す |
| `lambda:InvokeFunction` | `rc-avatar-image-<env>` | 画像の処理 |

タスク定義（`backend/ecspresso/api/<env>/ecs-task-def.json`）に、関数の名前を環境変数 `AVATAR_FUNCTION_NAME` で渡します。`ATTACHMENTS_BUCKET` と `AVATAR_FUNCTION_NAME` の両方があるときだけ、画像を変えられます。

## 4. API

### 4.1 自分の情報

`GET /api/me/` と `PATCH /api/me/`（[ID と表示名](../user-id/README.md)の 7.2）の応答に、次の2つを足します。

- `avatar_url`：今の画像の署名付き GET の URL。画像がなければ `null`
- `avatar_enabled`：画像を変えられる環境なら `true`

利用者の形（[ID と表示名](../user-id/README.md)の 7.1）にも `avatar_url` を足します。

### 4.2 画像の変更を始める

`POST /api/me/avatar/`

- 本文：`{"content_type": "image/png", "size": 12345}`
- 2 の決まりに合わなければ 400。回数の上限を超えたら 429。`avatar_enabled` が false なら 503。
- `Avatar` を `uploading` で作り、署名付き POST を返します。条件は、キー、`Content-Type` の一致、`content-length-range`（1 から 5 MB）、期限15分です。

```json
{"id": "<uuid>", "upload": {"url": "...", "fields": {...}}}
```

### 4.3 画像の変更を終える

`POST /api/me/avatar/<id>/complete/`

- 本文：`{"uploaded": true}`。S3 へのアップロードに失敗したら `false`。
- 本人の `Avatar` だけ。ほかの人のものは 404。
- 何回呼んでも同じ結果になります。`Avatar` の行をロックしてから、状態で次のように進めます。

| 呼んだときの状態 | すること | 応答 |
|---|---|---|
| `uploading` | `uploaded` が false なら `failed`。true なら `ListObjectsV2` で大きさを確かめ、合えば `scanning`、合わなければ `failed` にして、下の行に進む | 下の行のとおり |
| `scanning` で検査の結果がない | 何もしない | 202 `{"status": "scanning"}` |
| `scanning` で `THREATS_FOUND` | `infected` にする | 200 `{"status": "infected"}` |
| `scanning` で `NO_THREATS_FOUND` 以外 | `failed` にする | 200 `{"status": "failed"}` |
| `scanning` で `NO_THREATS_FOUND` | `processing` にしてコミットし、ロックを外してから Lambda を呼ぶ。成功したら `ready` にして利用者の `avatar` を替え、古い画像を消す。失敗したら `failed` | 200 `{"status": "ready", "me": {...}}` か 200 `{"status": "failed"}` |
| `processing` | 何もしない（ほかの呼び出しが処理している） | 202 `{"status": "processing"}` |
| `ready`、`infected`、`failed` | 何もしない | 200 で今の状態 |

### 4.4 画像を外す

`DELETE /api/me/avatar/`

- 利用者の `avatar` を空にし、画像を消します。204 を返します。画像がなくても 204 です。

### 4.5 検査の結果

`POST /api/internal/attachments/scan-results/`（今ある API）

- キーが `avatar-uploads/<利用者の主キー>/<画像の id>` の形なら、その `Avatar` の `scan_status` を記録します。`scan_status` がすでにあるもの、`uploading` と `scanning` 以外のものは、記録しません。
- 処理は始めません（3.3）。

## 5. 画面

- パス：`/profile`。上の帯の、自分の `Avatar` と表示名をプロフィールへのリンクにします。
- 画像：大きい `Avatar`（`lg` を足す）と、「画像を変える」「画像を外す」のボタンを出します。「画像を変える」はファイルを選ぶ欄を開きます。選んだ画像は、2 の決まりを画面でも確かめます。
- 画像を変えている間は、ボタンを押せなくし、読み込み中の印を出します。終わったら `GET /api/me/` を取り直します。`infected` と `failed` は、インラインの `Alert` で「画像を変えられませんでした。別の画像を選んでください」と出します。
- 表示名：今の表示名を入れた入力欄と、保存のボタンを出します。誤りは欄の下に出します。
- ID：ID を等幅の文字で出し、横にコピーのボタンを置きます。押すと `navigator.clipboard.writeText` でコピーし、「コピーしました」と2秒出します。コピーできなかったときは「コピーできませんでした。ID を選んでコピーしてください」と出します。
- `avatar_enabled` が false の環境（手元で S3 がないとき）は、画像のボタンを出しません。

## 6. ローカルとテスト

- 手元では、添付と同じく S3 がないので、画像は変えられません。表示名と ID の操作は手元で試せます。
- バックエンドの自動テストは、S3 と Lambda の呼び出しを botocore の Stubber で置き換えます。
- Lambda は、テストの中で Pillow で作った画像と、わざと壊したファイルでテストします。
- 本物の AWS での流れ（検査、Lambda、配信）は stg で確かめます。

## 7. 料金の見込み

- GuardDuty の検査：画像の変更1回につき1件。添付と合わせて月 1,000 件の無料の範囲（12か月）に収まる見込みです。
- Lambda：1回 1〜3 秒、1024 MB で、無料の範囲（月 40 万 GB 秒）に収まります。
- ECR のイメージが1つ増えます（Pillow だけなので 100 MB 前後）。

料金は見込みで、AWS の料金のページでは確かめていません。

## 8. 決めたこと

- Step Functions を使わず、API が Lambda を同期で呼ぶ。
- 元のファイルは GuardDuty で検査する。
- 処理を始めるのは、画面が呼び直す完了の API だけにする。
- 画像は署名付き GET の URL で配る。
- 中央を正方形に切り、256 px の WebP にする。
- 失敗は Slack に通知しない。

## 9. 作業計画での置き場所

[ID と表示名](../user-id/README.md)の Step の次に、新しい Step として足すことを勧めます。Step 6 の S3、GuardDuty、scan-result の Lambda を使います。
