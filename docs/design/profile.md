# プロフィールの画面の設計

作成日：2026-12-15

自分のプロフィールの画面と、プロフィール画像の仕様です。[作業計画](../roadmap.md)の「5. 余力があればやること」に置いています。前提として、[IDと表示名](user-id.md)を先に作ります。

## 1. どんな機能か

自分のプロフィールの画面を作ります。この画面で次のことができます。

- 表示名を変える
- 自分のIDをコピーする（招待してもらうために、相手に渡す）
- プロフィール画像を変える、外す

プロフィール画像は、メッセージ、メンバーの一覧、上の帯の`Avatar`に出します。画像がない利用者は、今と同じく頭文字と色で出します。

作らないもの：

- ほかの利用者のプロフィールの画面
- 画像の切り抜きの範囲を利用者が選ぶこと（中央を自動で切る）
- 画像や表示名の変更を、ほかの人の画面に即時に配ること
- プロフィール画像の失敗のSlackへの通知

## 2. プロフィール画像の決まり

| 項目 | 決まり |
|---|---|
| 受けるContent-Type | `image/jpeg`、`image/png`、`image/gif`、`image/webp`（添付の画像と同じ） |
| 大きさの上限 | 10 MB（添付の画像と同じ） |
| 作る画像 | 向きをEXIFのとおりに直し、中央を正方形に切り、256×256 pxのWebP（品質80）にする。短い辺が256 pxより小さい画像は、正方形に切るだけで大きくしない。GIFとアニメーションのWebPは1コマ目 |
| メタデータ | 作る画像には持ち越さない（添付の画像と同じ） |
| 元のファイル | 利用者に渡さない。処理の後に消す |
| 回数の上限 | 1人あたり、1時間に10回まで画像の変更を始められる。DBの行の数で数える |

256 pxは、今の`Avatar`の大きさ（最大の`md`）を、画素の密度が2倍の画面で出しても足りる大きさです。

## 3. 処理の仕組み

### 3.1 Step Functionsを使わない理由

APIがLambdaを直接、同期で呼び、結果をその場で受け取ります。添付ファイルのStep Functionsは使いません。理由は[ADR-0012](../adr/0012-avatar-without-step-functions.md)にあります。

### 3.2 マルウェアの検査

元のファイルは、添付と同じくGuardDutyのS3のマルウェア検査にかけ、脅威がないと分かってからLambdaで処理します。添付と同じバケットに、検査する接頭辞`avatar-uploads/`を足します。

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

- 検査の結果を受ける内部のAPI（`POST /api/internal/attachments/scan-results/`）は、キーが`avatar-uploads/`で始まるとき、プロフィール画像の検査の結果として記録します。scan-resultのLambdaは変えません。
- 処理を始めるのは、画面が呼ぶ完了のAPIだけです。検査の結果を受けるAPIは記録するだけで、Lambdaを呼びません。scan-resultのLambdaの読み取りの待ち時間は10秒なので、その中で画像の処理を待たせないためです。
- 画面は、完了のAPIが処理の終わりを返すまで、2秒ごとに呼び直します。2分たっても終わらなければ、画面は失敗として出します。
- 画面を閉じると、処理は始まりません。元のファイルは`avatar-uploads/`の1日のライフサイクルで消えます。

### 3.4 画像の状態

`apps.accounts`に`Avatar`を足します。

| 項目 | 型 | 中身 |
|---|---|---|
| `id` | UUID | 主キー。S3のキーにも使う |
| `user` | User | 画像を上げた利用者 |
| `content_type` | 文字列 | 受けたContent-Type |
| `size` | 整数 | バイト数 |
| `status` | 文字列 | 下の表 |
| `scan_status` | 文字列 | GuardDutyの検査の結果。添付の`scan_status`と同じ値 |
| `created_at`、`updated_at` | 日時 | |

`User`に`avatar`（`Avatar`への外部キー、空を許す、`on_delete=SET_NULL`）を足し、今出している画像を指します。

| `status` | 意味 |
|---|---|
| `uploading` | 署名付きPOSTを渡した。アップロードの完了を待っている |
| `scanning` | アップロードを確かめた。検査の結果を待っている |
| `processing` | Lambdaを呼んでいる |
| `ready` | 画像ができた |
| `infected` | GuardDutyが脅威を見つけた |
| `failed` | アップロード、検査、または画像の処理に失敗した |

- `uploading`のまま15分（署名付きPOSTの期限）、`scanning`のまま5分、`processing`のまま5分を過ぎたものは、APIが`failed`として扱います。`processing`が残るのは、Lambdaを呼んでいる途中でAPIのタスクが止まったときです。
- `infected`の元のファイルはすぐには消さず、`avatar-uploads/`の1日のライフサイクルで消します。バケットのポリシーが、脅威があると判定されたファイルの読み取りを拒むためです。

### 3.5 Lambda

| 項目 | 決まり |
|---|---|
| 名前 | `rc-avatar-image-<env>` |
| 置き場所 | `backend/ops/avatar/avatar-image/` |
| 動く場所 | VPCの外 |
| メモリ、時間の上限 | 1024 MB、30秒 |
| 入力 | `{"key": "avatar-uploads/<利用者の主キー>/<画像の id>"}` |
| 出力 | `{"key": "avatars/<利用者の主キー>/<画像の id>.webp"}` |
| 読めない画像 | `UnreadableFileError`を投げる（添付の画像と同じ） |
| 元のファイル | 成功しても失敗しても、最後に消す |
| 実行ロール | `avatar-uploads/`の読み取りと削除、`avatars/`への書き込み、ロググループへの書き込みだけ |

- Step Functionsから呼ぶ関数（`backend/ops/step-functions/`）とは別のまとまり（`backend/ops/avatar/`）に置きます。Makefileの`*-avatar`の入口、CIの`avatar`のジョブ、デプロイのワークフロー（`deploy-avatar-stg.yml`、`deploy-avatar-prd.yml`）、Terraformの`ecr.avatar`が、このフォルダの下の関数を扱います。Lambdaの関数は、Step Functionsから呼ぶ関数と同じく、デプロイのワークフローがlambrollで作ります（[ADR-0013](../adr/0013-lambda-functions-with-lambroll.md)）。
- 画像を開いて向きを直す処理は、`compress-image/images.py`と同じ書き方にします。フォルダごとに依存とイメージを持つ決まりなので、コードは写します。
- APIはLambdaを同期で呼びます（`InvocationType`は`RequestResponse`）。boto3の再試行は0回、読み取りの待ち時間は40秒にします。同じ画像を2回処理しないためです。

### 3.6 配信

- 画像は、添付のサムネイルと同じく、APIが署名付きGETのURL（期限1時間）を作って返します。CloudFrontは変えません。
- URLはAPIが返すたびに変わるので、ブラウザのキャッシュは効きにくくなります。画像は10 KB前後なので受け入れます。
- 画面を開いたまま1時間を過ぎるとURLが切れます。`Avatar`は、画像を読めなかったときに頭文字と色の表示に戻します。

### 3.7 S3のキーと設定

| 接頭辞 | 中身 | ライフサイクル | GuardDutyの検査 |
|---|---|---|---|
| `avatar-uploads/<利用者の主キー>/<画像の id>` | 元のファイル | 1日で消す | する |
| `avatars/<利用者の主キー>/<画像の id>.webp` | 作った画像 | 消さない | しない |

- 検査する接頭辞は`infra/stg/variables.tf`と`infra/prd/variables.tf`の`attachments.scan_prefixes`に足します。この値は、GuardDutyの保護の計画、バケットのポリシー（検査の前の読み取りを拒む文）、EventBridgeのルール、GuardDutyのロールが使っています。
- `avatar-uploads/`のライフサイクルは、同じファイルの`"attachments/" = 1`の並びに足します。
- 古い画像は、新しい画像に替えたときと、画像を外したときに、APIが消します。消すのに失敗したらログに残し、画像はそのまま残します。

### 3.8 ECSのタスクロールに足す権限

| 権限 | 対象 | 使う場面 |
|---|---|---|
| `s3:PutObject` | `avatar-uploads/*` | 署名付きPOST |
| `s3:ListBucket`（接頭辞`avatar-uploads/*`） | バケット | アップロードの確かめ（検査の前は`HeadObject`を拒まれるので、添付と同じく`ListObjectsV2`を使う） |
| `s3:GetObject` | `avatars/*` | 署名付きGET |
| `s3:DeleteObject` | `avatars/*` | 古い画像を消す |
| `lambda:InvokeFunction` | `rc-avatar-image-<env>:current` | 画像の処理 |

タスク定義（`backend/ecspresso/api/<env>/ecs-task-def.json`）に、関数の名前を、別名を付けて（`rc-avatar-image-<env>:current`）環境変数`AVATAR_FUNCTION_NAME`で渡します。`ATTACHMENTS_BUCKET`と`AVATAR_FUNCTION_NAME`の両方があるときだけ、画像を変えられます。

## 4. API

### 4.1 自分の情報

`GET /api/me/`と`PATCH /api/me/`（[IDと表示名](user-id.md)の7.2）の応答に、次の2つを足します。

- `avatar_url`：今の画像の署名付きGETのURL。画像がなければ`null`
- `avatar_enabled`：画像を変えられる環境なら`true`

利用者の形（[IDと表示名](user-id.md)の7.1）にも`avatar_url`を足します。

### 4.2 画像の変更を始める

`POST /api/me/avatar/`

- 本文：`{"content_type": "image/png", "size": 12345}`
- 2の決まりに合わなければ400。回数の上限を超えたら429。`avatar_enabled`がfalseなら503。
- `Avatar`を`uploading`で作り、署名付きPOSTを返します。条件は、キー、`Content-Type`の一致、`content-length-range`（1から10 MB）、期限15分です。

```json
{"id": "<uuid>", "upload": {"url": "...", "fields": {...}}}
```

### 4.3 画像の変更を終える

`POST /api/me/avatar/<id>/complete/`

- 本文：`{"uploaded": true}`。S3へのアップロードに失敗したら`false`。
- 本人の`Avatar`だけ。ほかの人のものは404。
- 何回呼んでも同じ結果になります。`Avatar`の行をロックしてから、状態で次のように進めます。

| 呼んだときの状態 | すること | 応答 |
|---|---|---|
| `uploading` | `uploaded`がfalseなら`failed`。trueなら`ListObjectsV2`で大きさを確かめ、合えば`scanning`、合わなければ`failed`にして、下の行に進む | 下の行のとおり |
| `scanning`で検査の結果がない | 何もしない | 202 `{"status": "scanning"}` |
| `scanning`で`THREATS_FOUND` | `infected`にする | 200 `{"status": "infected"}` |
| `scanning`で`NO_THREATS_FOUND`以外 | `failed`にする | 200 `{"status": "failed"}` |
| `scanning`で`NO_THREATS_FOUND` | `processing`にしてコミットし、ロックを外してからLambdaを呼ぶ。成功したら`ready`にして利用者の`avatar`を替え、古い画像を消す。失敗したら`failed` | 200 `{"status": "ready", "me": {...}}`か200 `{"status": "failed"}` |
| `processing` | 何もしない（ほかの呼び出しが処理している） | 202 `{"status": "processing"}` |
| `ready`、`infected`、`failed` | 何もしない | 200で今の状態 |

### 4.4 画像を外す

`DELETE /api/me/avatar/`

- 利用者の`avatar`を空にし、画像を消します。204を返します。画像がなくても204です。

### 4.5 検査の結果

`POST /api/internal/attachments/scan-results/`（今あるAPI）

- キーが`avatar-uploads/<利用者の主キー>/<画像の id>`の形なら、その`Avatar`の`scan_status`を記録します。`scan_status`がすでにあるもの、`uploading`と`scanning`以外のものは、記録しません。
- 処理は始めません（3.3）。

## 5. 画面

- 開き方：上の帯の、自分の`Avatar`と表示名をボタンにし、押すとプロフィールのダイアログ（題は「プロフィール」）を開きます。画面は移りません。ダイアログを開いている間は外側を暗くし、外側を押すかEscで閉じます。閉じるとフォーカスを開いたボタンに戻します。部品は`frontend/src/components/ui/Dialog.tsx`の`Dialog`と`DialogTrigger`です。
- パス：プロフィールのパスはありません。`/profile`を開かれたら`/`に移します（履歴は置き換えます）。
- 並び：幅640px以上では、ダイアログの幅を広げ（`Dialog`の`size="lg"`）、2列にします。左の列に画像と画像のボタンと決まりの説明、右の列に表示名の欄と保存のボタン、その下にIDの欄を置きます。幅640px未満では1列にし、余白と画像の大きさを詰めます。
- 大きさ：1280×720、768×1024、390×844のビューポートで、ダイアログの中身がスクロールせずに収まるようにします（`Dialog`の`max-h-[85dvh]`の中）。画像の変更に失敗したときの`Alert`や、表示名の誤りが出たときは、スクロールしてもかまいません。E2Eのテストで、3つのビューポートのそれぞれでダイアログの`scrollHeight`が`clientHeight`以下であることを確かめます。
- 画像：大きい`Avatar`（`lg`）と、「画像を変える」「画像を外す」のボタンを出します。「画像を変える」はファイルを選ぶ欄を開きます。選んだ画像は、2の決まりを画面でも確かめます。
- 画像の背景：`Avatar`で画像を出すときは、背景を白にします。透明な部分のある画像でも、IDから決まる色は見えません。画像がないときと、画像を読み込めなかったときは、頭文字とIDから決まる色の丸を出します。
- 画像を変えている間は、ボタンを押せなくし、読み込み中の印を出します。終わったら`GET /api/me/`を取り直します。途中でダイアログを閉じても処理は続け、終わったら同じく取り直します。開き直すと、変えている途中なら読み込み中の印と押せないボタンを、終わっていれば結果を出します。`infected`と`failed`は、インラインの`Alert`で「画像を変えられませんでした。別の画像を選んでください」と出します。
- 表示名：今の表示名を入れた入力欄と、保存のボタンを出します。誤りは欄の下に出します。
- ID：IDを等幅の文字で出し、横にコピーのボタンを置きます。押すと`navigator.clipboard.writeText`でコピーし、「コピーしました」と2秒出します。コピーできなかったときは「コピーできませんでした。IDを選んでコピーしてください」と出します。
- `avatar_enabled`がfalseの環境（手元でS3がないとき）は、画像のボタンを出しません。

## 6. ローカルとテスト

- 手元では、添付と同じくS3がないので、画像は変えられません。表示名とIDの操作は手元で試せます。
- バックエンドの自動テストは、S3とLambdaの呼び出しをbotocoreのStubberで置き換えます。
- Lambdaは、テストの中でPillowで作った画像と、わざと壊したファイルでテストします。
- 本物のAWSでの流れ（検査、Lambda、配信）はstgで確かめます。

## 7. 料金の見込み

- GuardDutyの検査：画像の変更1回につき1件。添付と合わせて月1,000件の無料の範囲（12か月）に収まる見込みです。
- Lambda：1回1〜3秒、1024 MBで、無料の範囲（月40万GB秒）に収まります。
- ECRのイメージが1つ増えます（Pillowだけなので100 MB前後）。

料金は見込みで、AWSの料金のページでは確かめていません。

## 8. 決めたこと

- Step Functionsを使わず、APIがLambdaを同期で呼ぶ。
- 元のファイルはGuardDutyで検査する。
- 処理を始めるのは、画面が呼び直す完了のAPIだけにする。
- 画像は署名付きGETのURLで配る。
- 中央を正方形に切り、256 pxのWebPにする。
- 失敗はSlackに通知しない。

## 9. 作業計画での置き場所

[作業計画](../roadmap.md)の「5. 余力があればやること」に置き、Stepには入れません。Step 6のS3、GuardDuty、scan-resultのLambdaを使います。[IDと表示名](user-id.md)の後に作ります。
