# Step 6 の添付ファイルの設計

作成日：2026-12-07
更新日：2026-12-10

[作業計画](../roadmap.md)の Step 6（添付ファイル）で作るものの仕様です。メッセージに画像、動画、PDF を添付でき、サムネイルが画面に出るところまでを作ります。画像と動画は、画面で見るための小さいファイル（表示用）も作ります。処理の流れに Step Functions を使う理由は [ADR-0009](../adr/0009-attachment-processing-step-functions.md) にあります。

料金は、ことわりのないかぎり確かめていない見込みです。作る issue で AWS の料金のページで確かめます。

## 1. 範囲

完了条件（作業計画から）：画像、動画、PDF を同時に添付でき、サムネイルが表示される。わざと壊れたファイルを送ると Slack に通知が来る。

作るもの：

- メッセージに、ファイルを4つまで添付する。送信のボタンを押した後に、ブラウザから S3 に直接アップロードする（署名付き URL）
- GuardDuty の S3 のマルウェア検査
- Step Functions：添付ファイルごとに、検査の結果とファイルの種類で分け、失敗したら再試行し、結果を API に知らせる
- Lambda：画像の表示用とサムネイル、動画の表示用（圧縮）とサムネイル（1コマの切り出し）、PDF のサムネイル（1ページ目の画像化）
- 画面：添付の選択、アップロードの進み具合、サムネイル、表示用の画像と動画、送った本人への処理中と失敗の表示、表示用のファイル（PDF は写し）を保存するリンク
- 失敗の通知：Step Functions の失敗 → EventBridge → SNS → Amazon Q Developer in chat applications → Slack

作らないもの：

- 添付ファイルの削除、メッセージの編集
- PDF の表示用のファイル（PDF は中身を変えずに渡し、保存して開く）
- 画像と動画の元のファイルを利用者に渡すこと（4 の「元のファイルの扱い」）
- PDF のメタデータを捨てること
- プロフィールのアイコン画像
- 添付ファイルの検索、一覧の画面
- 添付ファイルの別のリージョンやアカウントへの写し

## 2. 全体の流れ

```
ブラウザ
  | 1. メッセージの送信（POST /api/rooms/<id>/messages/、添付の名前、種類、大きさ）
  |    → メッセージができ、添付ごとの署名付き POST を受け取る。ほかの人の画面には、処理の終わった添付だけが出る（4）
  | 2. S3 に直接アップロード（ファイルごと、並列）
  | 3. アップロードの完了（POST /api/rooms/<id>/messages/<message_id>/attachments/complete/）
  v
Django（ECS）── 3 と検査の結果の両方がそろったら ──> Step Functions の実行を始める（添付ファイルごとに1回）
  ^                                                    |
  | 4. 検査の結果                                       | 入力の検査の結果で分ける：脅威あり → 危険として終える
  |                                                    | 種類で分ける
  |                                                    |   画像：Lambda が表示用とサムネイルを作る
  |                                                    |   PDF ：Lambda がサムネイルを作り、元のファイルを表示用の置き場所に写す
  |                                                    |   動画：Lambda が表示用に圧縮し、サムネイルを作る
  |                                                    | 元のファイルを消す
  |                                                    | 結果を知らせる Lambda（VPC の中）
  |<────────────────────────────────────────────────── 内部向けの API に結果を送る
  |
  | WebSocket で「サムネイルと表示用のファイルができた」「失敗した」を配る
  v
ブラウザ（サムネイルと表示用のファイルは、署名付き GET の URL で S3 から読む。元のファイルは読まない）

4. S3 にオブジェクトができる → GuardDuty が検査し、オブジェクトにタグを付ける（3 と並行して動く）
   → 検査の結果のイベント（EventBridge）→ 検査の結果を知らせる Lambda（VPC の中）→ 内部向けの API
Step Functions の実行が失敗 → EventBridge → SNS → Amazon Q Developer → Slack
```

## 3. 添付ファイルの決まり

| 種類 | 受ける Content-Type | 大きさの上限 | サムネイル | 表示用 |
|---|---|---|---|---|
| 画像 | `image/jpeg`、`image/png`、`image/gif`、`image/webp` | 10 MB | 長い辺を 400px に縮め、WebP にする。GIF は1コマ目 | 長い辺を 2048px まで縮め（小さければそのまま）、WebP にする。GIF は1コマ目 |
| 動画 | `video/mp4`、`video/quicktime` | 100 MB | 1秒目（1秒より短ければ最初）の1コマを切り出し、画像と同じように縮める | H.264 と AAC の MP4。長い辺を 1280px まで縮める（小さければそのまま） |
| PDF | `application/pdf` | 20 MB | 1ページ目を画像にし、画像と同じように縮める | 作り直さない。検査を通った元のファイルを、中身を変えずに表示用の置き場所に写す |

- 1つのメッセージに4つまで。本文は、添付があれば空でよい。
- 画像と動画は、元のファイルを利用者に渡さない。表示にも保存にも、表示用のファイルを使う。
- 元のファイルは、処理が終わったら消す（成功しても失敗しても）。サムネイルと表示用のファイルは、アップロードから90日で消す。90日を過ぎた添付は、画面に「保存期間を過ぎたため表示できません」と出す。DB の添付の行は残し、どのメッセージに何が付いていたかは分かるようにする。
- 種類は、ブラウザが送る Content-Type と、アップロードの後に S3 で確かめた Content-Type と大きさで決める。中身が種類と合わないファイル（拡張子だけ変えたものなど）は、Lambda が読めずに失敗する。失敗は送った本人の画面に出し、Slack に通知する。これが完了条件の「わざと壊れたファイル」にあたる。
- サムネイルと表示用のファイルには、元のファイルのメタデータ（写真の EXIF の位置情報、動画の撮影日時や場所など）を入れない。PDF は中身を変えないので、作者名などのメタデータが残る。
- ファイル名は、画面に出すためだけに DB に残す（255文字まで）。S3 のキーには使わない。
- 動画の圧縮の形（H.264、1280px）は、stg で画質、大きさ、かかる時間を見て、合わなければ変える。

## 4. データのモデル

`apps.rooms` に `Attachment` を足す。

| 項目 | 型 | 中身 |
|---|---|---|
| `id` | UUID | 主キー。S3 のキーにも使う |
| `message` | Message | 添付したメッセージ。ルームと送った人は、メッセージから分かる |
| `kind` | 文字列 | `image`、`video`、`pdf` |
| `content_type` | 文字列 | 受けた Content-Type |
| `size` | 整数 | バイト数 |
| `filename` | 文字列 | 元のファイル名（画面に出すだけ） |
| `status` | 文字列 | 下の表 |
| `display_status` | 文字列 | 表示用のファイルの状態。`none`（まだない、または作らない）、`ready`、`failed` |
| `scan_status` | 文字列 | GuardDuty の検査の結果。空（まだ届いていない）、`NO_THREATS_FOUND`、`THREATS_FOUND`、`UNSUPPORTED`、`ACCESS_DENIED`、`FAILED`。画面には返さない |
| `created_at` | 日時 | |

| `status` | 意味 |
|---|---|
| `uploading` | メッセージを作った。アップロードの完了を待っている |
| `processing` | アップロードを確かめた。検査とサムネイル作りの途中 |
| `ready` | サムネイルができた（画像は表示用も、PDF は表示用の置き場所への写しも） |
| `infected` | GuardDuty が脅威を見つけた。元のファイルは消した |
| `failed` | アップロードできなかった、検査できなかった、またはサムネイルを作れなかった |

`display_status` は、`ready` の添付の表示用のファイルの状態です。画像は、サムネイルと同じ Lambda で作るので、`status` が `ready` になるときに `display_status` も `ready` になります。PDF も、写しができた後に `status` と `display_status` を同時に `ready` にします。動画も、圧縮とサムネイル作りを同じ Lambda で行うので、`status` と `display_status` が同時に `ready` になります。作れなかったら `status` を `failed` にします。

90日を過ぎた添付は、`status` にかかわらず API が `expired` として返す（DB の値は変えない）。

#### 出せる添付

`status` と `display_status` がどちらも `ready` の添付を「出せる添付」と呼ぶ。

| 添付の状態 | 送った本人の画面 | ほかの人の画面 |
|---|---|---|
| アップロードと処理の途中（`uploading`、`processing`、`ready` で `display_status` が `none`） | ファイルのアイコンを読み込み中にする。アップロードの間は進み具合も出す | 出さない |
| 出せる添付 | サムネイル。押すと表示用のファイル（7） | 送った本人と同じ |
| 失敗（`failed`、`infected`、`display_status` が `failed`） | ファイルのアイコンを ✕ にし、失敗したことが分かるようにする | 出さない（なかったものとして扱う） |
| `expired` | 「保存期間を過ぎたため表示できません」 | 出せる添付だったものだけ、送った本人と同じ |

- 本文が空で添付だけのメッセージは、ほかの人には、出せる添付が1つできるまでメッセージごと出さない。添付がすべて失敗したら、ほかの人には出さないまま。
- 本文のあるメッセージは、ほかの人にも本文をすぐに出し、添付は出せるものから出す。

#### 元のファイルの扱い

- 元のファイル（`attachments/` の下）は、利用者に渡さない。署名付き GET の URL も作らない。
- Step Functions が、添付の処理を終えたら（成功しても失敗しても）元のファイルを消す（6.3）。
- `attachments/` は一時置き場として扱い、消し損ねたものと、どのメッセージにも付かずに残ったものは、1日のライフサイクルで消す（6.1）。

S3 のキー：

- 元のファイル：`attachments/<room_id>/<attachment_id>`
- サムネイル：`thumbnails/<room_id>/<attachment_id>.webp`
- 表示用：`display/<room_id>/<attachment_id>.webp`（画像）、`display/<room_id>/<attachment_id>.mp4`（動画）、`display/<room_id>/<attachment_id>.pdf`（PDF の写し）

## 5. API

### 5.1 メッセージの送信

`POST /api/rooms/<room_id>/messages/` の本文に `attachments`（4つまで）を足す。

- 本文：`{"body": "", "attachments": [{"filename": "a.png", "content_type": "image/png", "size": 12345}]}`
- 3 の決まりに合わなければ 400。
- メッセージと、添付を `uploading` で作る。コミットの後に、メッセージを WebSocket で配る（ほかの人への配り方は 5.3）。
- 応答のメッセージの添付に、S3 の署名付き POST を付ける。条件は、キー、`Content-Type` の一致、`content-length-range`（1 から上限まで）、期限15分（100 MB の動画を遅い回線で送れるよう、長めにする）。署名付き PUT は大きさを制限できないので使わない。

  ```json
  {"id": "<uuid>", "status": "uploading", "upload": {"url": "...", "fields": {...}}}
  ```

### 5.2 アップロードの完了

`POST /api/rooms/<room_id>/messages/<message_id>/attachments/complete/`

- 本文：`{"uploaded": ["<uuid>", …], "failed": ["<uuid>", …]}`。画面が、S3 へのアップロードの成否を添付ごとに送る。
- 送った本人だけ。添付が `uploading` でなければ、その添付は何もしない（2回呼ばれても同じ結果になる）。
- `uploaded` の添付は、S3 の `ListObjectsV2` で、オブジェクトがあり、大きさが送信のときと同じかを確かめる（バケットのポリシーが、検査の前の `GetObject` と `HeadObject` を拒むため。Content-Type は署名付き POST の条件で同じに限る）。合えば `processing`、合わなければ `failed`。`failed` の添付は `failed` にする。
- この呼び出しで `processing` にした添付のうち、検査の結果（`scan_status`）がすでにあるものについて、コミットの後に添付ごとに Step Functions の実行を始める（6.3）。検査の結果がまだない添付は、検査の結果を受ける API（5.5）が始める。始められなかった添付は `failed` にしてログに残す。
- 同じメッセージの完了と検査の結果が同時に来ても、実行を2回始めないよう、メッセージの行をロックする。
- 結果を WebSocket の `message.updated` で配る。

送信の途中で止まったとき（タブを閉じた、回線が切れた）は、完了が呼ばれず、添付は `uploading` のまま残る。メッセージの一覧の API は、`uploading` のまま1時間を過ぎた添付を `failed` として返す。上がっていたファイルは、どのメッセージにも表示されず、`attachments/` の1日のライフサイクルで消える。

### 5.3 メッセージの一覧と配信

メッセージの JSON に `attachments` を足す。

```json
{"id": "…", "kind": "video", "filename": "a.mp4", "size": 12345, "status": "ready",
 "display_status": "none",
 "thumbnail_url": "https://…", "display_url": "https://…", "file_url": "https://…"}
```

- `status` は 4 の表の値か `expired`。
- 返す添付は、見る人で変える（4 の「出せる添付」）。
  - 送った本人には、すべての添付を返す。
  - ほかの人には、出せる添付と、出せる添付だった `expired` だけを返す。本文が空で、ほかの人に返す添付が1つもないメッセージは、ほかの人の一覧に入れない。
  - この絞り込みは DB の問い合わせの条件で行う。取ってきた後に除くと、カーソルで区切ったページが短くなったり空になったりして、画面が古いメッセージを読み終えたと誤るため。
- URL は出せる添付にだけ付ける。元のファイル（`attachments/`）を指す URL は作らない。
  - `thumbnail_url`：サムネイル。
  - `display_url`：画像と動画の表示用のファイル。PDF には付けない。
  - `file_url`：保存するファイル。画像と動画は表示用のファイル、PDF は表示用の置き場所の写しを指す。`Content-Disposition: attachment` を付け、ブラウザで開かずに保存させる。保存するときのファイル名は、画像と動画は元のファイル名の拡張子を表示用のファイルの形式（`.webp`、`.mp4`）に変えたもの、PDF は元のファイル名のまま。
- 3つとも S3 の署名付き GET の URL で、期限は1時間。
- 画面は WebSocket の接続を1時間で張り直し、そのときに一覧を取り直すので、URL も新しくなる。
- 結果が出たら、WebSocket で次を配る。`message` はメッセージの一覧の1件と同じ形。

  ```json
  {"type": "message.updated", "message": {…}}
  ```

- WebSocket で配るメッセージ（送信のときの配信と `message.updated`）も、一覧と同じく見る人で変える。WebSocket の接続（consumer）が、つないでいる人に合わせて添付を絞ってから送り、ほかの人に返すものがなければ送らない。
- ほかの人の画面では、本文が空のメッセージが、`message.updated` で初めて届くことがある。画面は、一覧にない id の `message.updated` を、新しいメッセージとして時刻の順に入れる。

### 5.4 結果を受ける内部の API

`POST /api/internal/attachments/results/`

- 本文：`{"message_id": 1, "results": [{"id": "<uuid>", "status": "ready", "display_status": "ready"}, …]}`。`status` と `display_status` は、どちらか片方だけでもよい。
- 1つのメッセージについて、添付ごとに何回も呼ばれる。
- `status` は `processing` から `ready`、`infected`、`failed` にだけ変える。`display_status` は、`status` が `ready` の添付の `none` から `ready` か `failed` にだけ変える。それ以外の変化と、すでに同じ値のものは何もしない（Lambda の再試行と、順番の入れ替わりに備える）。
- 何かが変わったときだけ、`message.updated` を配る。
- 呼ぶのは、結果を知らせる Lambda だけ。ヘッダー `X-Internal-Token` の値を、Secrets Manager の値と比べる（タイミングの差の出ない比べ方）。セッションと CSRF は使わない。
- CloudFront からは届かないようにする。WAF のルールで `/api/internal/` を止め、Django でもトークンで確かめる。

### 5.5 検査の結果を受ける内部の API

`POST /api/internal/attachments/scan-results/`

- 本文：`{"key": "attachments/<room_id>/<attachment_id>", "scan_status": "NO_THREATS_FOUND"}`。`scan_status` は 4 の `scan_status` の空でない値。
- 呼ぶのは、検査の結果を知らせる Lambda だけ（6.4）。認証は 5.4 と同じ `X-Internal-Token`。
- キーから添付を探す。キーの形が違うもの、添付がないもの、`scan_status` がすでに入っている添付は、ログに残して何もしない（EventBridge と Lambda の再試行で、同じイベントが2回届くことがある）。`uploading` と `processing` 以外の添付も、記録しない。
- 添付が `processing`（アップロードの完了が済んでいる）なら、`scan_status` を記録し、コミットの後にその添付の実行を始める。`uploading` なら記録だけにし、アップロードの完了の API が始める。
- 5.2 と同じく、メッセージの行をロックする。アップロードの完了と検査の結果のどちらが先に来ても、後に来た側が実行を1回だけ始める。
- 実行を始められなかった添付は `failed` にし、`message.updated` を配る。それ以外は、画面に出す値が変わらないので配らない。
- 何もしなかったときも含めて 204 を返す。検査の結果のイベントが届かなかった添付は、処理の上限（6.7）を過ぎて `failed` として返る。

## 6. AWS の構成

### 6.1 S3

- バケット `rc-attachments-<env>`。パブリックアクセスはすべて止める。暗号化は SSE-S3。
- CORS：画面のオリジン（`APP_ORIGIN`）からの `POST` だけを許す。サムネイルと表示用のファイルは `<img>` と `<video>` で読むので、GET の CORS は要らない。
- バージョニングはしない。添付の削除の機能がなく、上書きもしない（キーは毎回新しい UUID）ため。
- バックアップ（[構成の全体像](architecture.md)の 3.6 で Step 6 に回したもの）：取らない。添付を消す機能がなく、誤って消すのは Terraform の操作だけなので、バケットに `prevent_destroy` を付けて防ぐ。
- ライフサイクル：接頭辞ごとにルールを分ける。
  - `attachments/`（一時置き場）：作ってから1日で消す。処理の後に Step Functions が消し損ねたもの、送信の途中で止まってどのメッセージにも付かないもの、署名付き POST の期限の間に上げ直されたもの（下の「上げ直し」）が、これで消える。動画の処理のやり直し（6.3）は1日より十分短く終わる。
  - `thumbnails/` と `display/`：作ってから90日で消す。
- 上げ直し：署名付き POST は期限の15分の間なら何回でも使えるので、送った本人は、処理が終わって元のファイルが消えた後でも、同じキーにファイルを上げ直せる。上げ直したファイルは、どこからも読まれず、利用者にも渡らないまま、1日のライフサイクルで消える。GuardDuty はこのファイルも検査するので、検査の料金だけがかかる。
- バケットのポリシー：
  - HTTPS 以外の通信を拒む。
  - `attachments/` の下（GuardDuty が検査する接頭辞）の `s3:GetObject` と `s3:GetObjectVersion` を、タグ `GuardDutyMalwareScanStatus` が `NO_THREATS_FOUND` でなければ拒む（`s3:ExistingObjectTag/GuardDutyMalwareScanStatus` の `StringNotEquals`。タグがないときも拒む）。`HeadObject` の権限も `s3:GetObject` なので、同じく拒まれる。文と操作は、GuardDuty ユーザーガイドの「Using tag-based access control (TBAC) with Malware Protection for S3」の例に合わせる。
  - 理由：署名付き POST は期限の15分の間なら何回でも使えるので、送った本人は、検査が終わった後でも同じキーの元のファイルを差し替えられる。ポリシーがなければ、検査の後に差し替えた、検査していない内容を、処理の Lambda と PDF の写し（6.3）が読みうる。差し替えたファイルは GuardDuty が検査し直してタグを付け直すので、検査の前と、マルウェアと判定された後のファイルは、どの主体が読んでも 403 になる。
  - 同じ接頭辞で、タグ `GuardDutyMalwareScanStatus` を付ける `s3:PutObject`、`s3:PutObjectTagging`、`s3:PutObjectVersionTagging` を拒む（`s3:RequestObjectTagKeys`）。ほかの主体がこのタグを付けると、検査していないファイルを読めるようになるため。資料の同じ例にある文。
  - GuardDuty の検査のロールは、タグを付ける前に読み、タグを付けるので、`aws:PrincipalArn` の条件でこの2つの文から外す。処理の Lambda は、Step Functions が `NO_THREATS_FOUND` を確かめた後にだけ元のファイルを読むので、外さない。
  - サムネイル（`thumbnails/`）と表示用のファイル（`display/`）は検査しないので、これらの文の対象にしない。
- VPC に S3 のゲートウェイエンドポイントを足し、プライベートサブネットのルートテーブルに付ける。プライベートサブネットの API のタスクが S3 を読む通信を、NAT インスタンスに通さないため。ゲートウェイエンドポイントは料金がかからない。

### 6.2 GuardDuty の S3 のマルウェア検査

- バケットごとの保護の計画（Malware Protection plan）を、stg と prd のバケットに作る。GuardDuty の本体（ディテクター）を有効にしなくても使える。この場合、GuardDuty の検知の結果（finding）は作られず、検査の結果は EventBridge と、オブジェクトのタグで受け取る。
- 検査の結果は、EventBridge の既定のイベントバスのイベント（`detail-type` が `GuardDuty Malware Protection Object Scan Result`）で受ける。ルールは、`source` が `aws.guardduty`、`detail.s3ObjectDetails.bucketName` が添付のバケット、`detail.s3ObjectDetails.objectKey` が `attachments/` で始まるものを、検査の結果を知らせる Lambda（6.4）に送る。Lambda はキー（`objectKey`）と結果（`detail.scanResultDetails.scanResultStatus`）を API（5.5）に送る。イベントの形は、GuardDuty ユーザーガイドの「Monitoring S3 object scans with Amazon EventBridge」の例に合わせる。
- 検査するのは `attachments/` の下だけ。サムネイルと表示用のファイルは検査しない。
- 検査の結果のタグ（`GuardDutyMalwareScanStatus`）を付ける設定にする。値は `NO_THREATS_FOUND`、`THREATS_FOUND`、`UNSUPPORTED`、`ACCESS_DENIED`、`FAILED`。タグは、バケットのポリシー（6.1）で検査の前のファイルを読ませないために使う。処理の流れは、タグではなくイベントの結果で分ける。
- GuardDuty が使う IAM ロール（オブジェクトを読み、タグを付ける）を作る。
- 上限：検査できるオブジェクトは 100 GB まで。添付の上限（100 MB）はこれより十分小さい。
- 料金：アカウントとリージョンごとに、毎月 1,000 件と 1 GB までは12か月無料。超えた分は、検査したデータ量（バージニア北部で 1 GB あたり 0.09 USD）とオブジェクトの数で請求される。東京の単価は作る issue で確かめる。

### 6.3 Step Functions

標準のワークフロー（Standard）を1つ、環境ごとに作る（`rc-attachments-<env>`）。実行は添付ごとに1回で、実行の名前は添付の id にする（同じ名前の2回目の実行は、ステートマシンが拒む）。入力は `{"message_id": 1, "attachment": {"id": "…", "kind": "image", "key": "…"}, "scan_status": "NO_THREATS_FOUND"}`。`scan_status` は API が記録した検査の結果（5.5）。

```
Choice：scan_status で分ける
  THREATS_FOUND → 元のファイルを消す（S3 の DeleteObject）→ infected
  NO_THREATS_FOUND 以外 → failed
Choice：kind で分ける（Lambda には Retry：一時的なエラーを2回まで。Catch：失敗 → failed）
  画像：compress-image（表示用とサムネイル）→ ready、表示用 ready
  PDF ：thumbnail-pdf → 元のファイルを display/ に写す（S3 の CopyObject）→ ready、表示用 ready
  動画：compress-video（表示用とサムネイル。1回の上限 900 秒）→ ready、表示用 ready
元のファイルを消す（S3 の DeleteObject。infected 以外のすべての道が通る。検査の結果で failed になったもの、kind の処理の成功と failed を含む。infected はもう消してある）
結果を知らせる Lambda（Retry：API が応えないときに、間をあけて数回）
Choice：結果が failed、infected、または表示用が failed → Fail（実行を失敗にして、Slack に通知させる）
```

- PDF の写しは、`TaggingDirective` を `REPLACE` にして、検査の結果のタグを写さない。`display/` は検査の対象ではなく、タグを持たせる意味がないため。
- 元のファイルを消すのに失敗しても、添付の結果は変えずに先へ進む（Catch）。残ったファイルは `attachments/` の1日のライフサイクルで消える。
- 動画の関数は1回が最長 900 秒（Lambda の上限）。一時的なエラーで2回やり直しても、API が処理中の添付を失敗として扱うまでの時間（6.7 の処理の上限、1時間）より短い。

- Express ではなく Standard にするのは、動画の圧縮を待つ時間が5分を超えうることと、実行の履歴をコンソールで図として見せるため。料金は状態の遷移の数で決まり、毎月 4,000 回まで無料（期限なし）、超えると 1,000 回あたり 0.025 USD。検査の結果を待つループがないので、1つの添付で10回ほどになり、この使い方なら無料の範囲に収まる見込み。
- 実行を始めるのは Django の API（アップロードの完了の API と、検査の結果を受ける API のうち、後に来た側）。ECS のタスクロールに、このステートマシンの `states:StartExecution` だけを許す。
- ステートマシンの実行ロール（`rc-attachments-state-machine-<env>`。`infra/modules/aws/iam_role`）には、4つの関数の `lambda:InvokeFunction`（版を付けない ARN と `:$LATEST` の ARN）と、S3 について、`attachments/` の `s3:DeleteObject`、PDF の写しのための `attachments/` の `s3:GetObject` と `display/` の `s3:PutObject` を許す。タグは読まないので、`s3:GetObjectTagging` は許さない。

ステートマシンの定義の持ち方：

- 定義（ASL の JSON）は `infra/modules/aws/step_functions/attachments.asl.json` に置く。Terraform は `templatefile()` で読み、変数は `env` と `account_id` だけにする。アカウント ID はリポジトリに書かず、`data "aws_caller_identity"` から渡す。
- Lambda の ARN やバケットの名前は、変数を埋めた文字列で書く（例：`arn:aws:lambda:ap-northeast-1:${account_id}:function:rc-compress-image-${env}:$LATEST`）。Terraform のリソースの参照にはしない。
- `templatefile()` は `${...}` と `%{...}` を変数と命令として読む。JSONata の `{% ... %}` はそのまま書ける。定義に `${` や `%{` をそのまま書くときは、`$${`、`%%{` と書く。

流れを変えるときは、stg ではコンソールで直し、Terraform は prd への展開に使う。

1. stg のコンソールの Workflow Studio で定義を直して保存し、画面から添付を送って確かめる。
2. コンソールの定義をコピーして `attachments.asl.json` に上書きする。アカウント ID を `${account_id}` に、`stg` を `${env}` に置き換える（Lambda の関数名、バケットの名前、`CopySource` の式の中）。
3. 手元で stg の plan を動かし、ステートマシンに差分が出ないことを確かめる。差分が出たら、置き換えの漏れか、写していない変更がある。
4. PR を develop にマージする。prd には、main に入れた後に main から apply して展開する。

1 で保存してから 4 で develop に入るまでの間に stg を apply すると、コンソールの変更がファイルの古い定義に戻る。stg の plan でステートマシンの `definition` に覚えのない差分が出たら、apply せずに 2 を先にする。

### 6.4 Lambda

| 名前 | 動く場所 | 中身 |
|---|---|---|
| `rc-compress-image-<env>` | Lambda | Pillow で表示用（2048px）とサムネイル（400px）を作り、どちらも WebP にする。EXIF の向きを画素に反映してから、メタデータを捨てる |
| `rc-compress-video-<env>` | Lambda | 元の動画を `/tmp` に落とす。ffmpeg で1コマを切り出して Pillow でサムネイルを作り、同じファイルを H.264 と AAC の MP4 に圧縮し（長い辺 1280px、`-movflags +faststart`、メタデータを捨てる）、両方を S3 に置く |
| `rc-thumbnail-pdf-<env>` | Lambda | pypdfium2 で1ページ目を画像にし、Pillow で縮める |
| `rc-notify-result-<env>` | Lambda（VPC の中） | 結果を内部向けの API に送る |
| `rc-scan-result-<env>` | Lambda（VPC の中） | EventBridge から GuardDuty の検査の結果のイベントを受け、内部向けの API（5.5）に送る |

- すべて Python、x86_64、コンテナイメージにそろえる。既存の ECS のタスク、`mk/aws.mk` のビルド（`linux/amd64`）と同じにし、ビルド、ECR への登録、デプロイを1つの仕組みで済ませるため。
- サムネイルと表示用のファイルを作る Lambda は VPC の外に置く。S3 にしか触らないので、NAT を通さずに済む。
- 結果を知らせる Lambda と検査の結果を知らせる Lambda は VPC の中（プライベートサブネット）に置き、内部向けの ALB に HTTPS で送る。2つは同じ SG（`rc-notify-result-<env>`）とトークンのシークレットを使い、ALB の SG に、この SG からの 443 を足す。トークンは Secrets Manager から NAT インスタンスを通って読む。実行ロールは関数ごとに分ける。
- 検査の結果を知らせる Lambda は、EventBridge から非同期で呼ばれる。API が 5xx を返すか応えないとき、4xx を返したときは、例外を投げて Lambda の非同期呼び出しの再試行（既定で2回）に任せる。夜間に API を止めている間（6.7）は届かないが、その間はメッセージを送れないので、新しい検査も起きない。
- Lambda のイメージの更新は、デプロイのワークフローが `aws lambda update-function-code` で行う。Terraform は関数を作るだけで、イメージの URI の変化を無視する（`ignore_changes`）。Step Functions は `$LATEST` を呼ぶ。

動画の関数：

- 圧縮を Lambda で行う理由は [ADR-0009](../adr/0009-attachment-processing-step-functions.md) にある。1回が15分までなので、長くてビットレートの低い動画（100 MB で1時間の画面の録画など）は圧縮に失敗し、送った本人の画面で ✕ になる。動画の長さの上限は設けない。
- メモリは 3008 MB（約 1.7 vCPU。このアカウントの関数のメモリの上限）、時間の上限は 900 秒、`/tmp` は 2048 MB から始め、stg で圧縮にかかる時間を測って見直す。`/tmp` には元の動画と圧縮した動画を置く。
- ffmpeg の時間の上限（`compress.py` の `FFMPEG_TIMEOUT_SECONDS`）は 780 秒にし、ダウンロード、サムネイル、アップロードの分を残す。
- サムネイルと表示用の動画を両方作れたときだけ S3 に置く。ffmpeg が動画を読めない、または圧縮できないときは `UnreadableFileError` を投げ、Step Functions はやり直さない。S3 の読み書きの失敗は botocore の例外のまま投げる。
- 実行ロール（`rc-compress-video-<env>`）に許すのは、このバケットの `attachments/` の読み取り、`thumbnails/` と `display/` への書き込み、この関数のロググループへの書き込みだけ。

ライセンス：

- ffmpeg は LGPL か GPL のバイナリで、リポジトリには入れず、コンテナイメージのビルドのときに取ってくる。コマンドとして使うだけなので、`THIRD_PARTY_NOTICES.md` に使っていることを書く。PDF には AGPL の PyMuPDF は使わず、pypdfium2（Apache-2.0 か BSD-3-Clause）を使う。
- ffmpeg を取ってくる Dockerfile の層は、コードを写す層より前に置き、版とチェックサムを固定する。CI のビルドは `docker/build-push-action` の GitHub Actions のキャッシュ（`cache-from` と `cache-to` の `type=gha`）を使い、ffmpeg の版を変えないかぎり、取り直さない。

### 6.5 ソースの置き場所

```
backend/ops/step-functions/
  compress-image/      Lambda
  compress-video/      Lambda
  thumbnail-pdf/       Lambda
  notify-result/       Lambda
  scan-result/         Lambda
mk/lambda.mk           Lambda のイメージを手元で動かす入口
```

- フォルダの名前は、ECR のリポジトリ（`rc-<フォルダ名>-<env>`）と Lambda の関数の名前にそのまま使う。`mk/aws.mk` が、Makefile のあるフォルダの名前からリポジトリの名前を作るため。
- それぞれのフォルダに、`Dockerfile`、`Makefile`、`pyproject.toml`、`uv.lock`、コード、`tests/` を置く。依存（Pillow、pypdfium2 など）はフォルダごとに持つ。ruff の設定は `backend/pyproject.toml` を `extend` で引き継ぐ。
- Makefile は次の形にし、フォルダの中で `make build-image ENV=stg` などを動かせるようにする。

  ```make
  ROOT_DIR := ../../../../
  include $(ROOT_DIR)mk/aws.mk
  include $(ROOT_DIR)mk/lambda.mk
  ```

- `mk/lambda.mk` には、Lambda のイメージを手元で動かす入口を置く。Lambda のベースイメージに入っている Runtime Interface Emulator で、`make run-local` がコンテナを起動し、`make invoke-local EVENT=<JSON のファイル>` が関数を呼ぶ。
- `compress-video` の Makefile には、手元の動画のファイルをイメージの中の ffmpeg で圧縮して結果を確かめる入口（`make compress-local`）と、イメージの中の ffmpeg でテストを動かす入口（`make test-image`）も置く。
- 処理の中身（画像を縮める、動画を圧縮する）は、S3 を読み書きする部分と分け、手元のファイルでテストできるようにする。
- CI では、フォルダごとに ruff と pytest を動かし、イメージのビルドを確かめる。

### 6.6 失敗の通知

- EventBridge のルールで、ステートマシンの実行の状態が `FAILED`、`TIMED_OUT`、`ABORTED` になったものを、SNS のトピック `rc-alerts-<env>` に送る。
- SNS から Amazon Q Developer in chat applications で Slack のチャンネルに送る。Slack のワークスペースとチャンネルをつなぐ操作は、最初の1回だけ人がコンソールで行い、ワークスペースとチャンネルの ID は SSM パラメータストアに置き、Terraform が読む（[手順](../operations/slack-alerts.md)）。この SNS のトピックは、Step 7 の CloudWatch のアラームでも使う。

### 6.7 夜間と休日

- 止めている間（3:00〜12:00）は API がないので、メッセージを送れず、新しい処理は始まらない。
- 3:00 の直前に始まった処理は、結果を知らせる Lambda が API に届かず、再試行の後に失敗する。添付は `processing` のまま残る。この場合も Slack に通知が来る。
- メッセージの一覧の API は、送信から、アップロードの上限（1時間）と処理の上限（1時間）を足した時間を過ぎても `processing` の添付を `failed` として返す。動画で `display_status` が `none` のままのものは、`display_status` を `failed` として返す。処理の上限は、動画の圧縮のやり直しを含む最長の時間（6.3）より長くする。
- 3:00 の直前に始まった処理は、表示用のファイルとサムネイルができても結果を API に知らせられず、元のファイルも消える。その添付は、送り直さないかぎり出せないままになる。夜間に送ることはまれで、送り直せば済むので、この扱いでよいとする。

### 6.8 処理にかかる時間

ほかの人の画面にサムネイルが出るまでの時間は、主に GuardDuty の検査の時間と、Lambda のコールドスタート（しばらく使われていなかったときの初めの1回）で決まる。どちらも AWS の資料に目安がないので、stg で画像、動画、PDF ごとに測る。Lambda のコールドスタートをなくす設定（プロビジョニングされた同時実行）は、常に料金がかかるので使わない。

検査の結果は、EventBridge のイベントで受け、届いた時点で処理を始める（5.5）。オブジェクトのタグを5秒ごとに読んで待つ形では、stg の実行 9（6.4 MB の画像）の合計 7.7 秒のうち 5.05 秒が待ちだった。検査の結果を知らせる Lambda のコールドスタートと、VPC の中から API に届くまでの時間が、その代わりに足される。

動画は、圧縮が終わるまでどの画面にも出ないので、圧縮の時間がそのまま待ちになる。ECS のタスクで圧縮していたときの stg の実行 11（58.6 MB）では、`CompressVideo` の 71.7 秒のうち、ダウンロード、圧縮、アップロードは 19.6 秒で、残りは Fargate の準備と後片付けだった（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。Lambda で同じ大きさの動画を送り、合計の時間と `CompressVideo` の時間を測って、関数のメモリと圧縮の設定を見直す。カメラで撮った映像、4K、HEVC は、テスト用の映像より圧縮に時間がかかる。

## 7. 画面

- チャットの送信欄に、添付のボタンを足す。選んだファイルは、3 の決まりを画面でも確かめ、送信欄に並べる。
- 送信のボタンを押すと、メッセージの送信の API を呼び、すぐに一覧にメッセージを出す。そのあと添付ごとに S3 へ並列にアップロードし、進み具合を出す。送った本人の画面では、アップロードの間とサーバーの処理の間、ファイルのアイコンを読み込み中にする（アップロードの間は進み具合も出す）。
- アップロードが終わったら（失敗したものも含めて）、完了の API を呼ぶ。
- メッセージの添付は、サムネイルを並べて出す。動画と PDF は、サムネイルに種類の印を付ける。
- 画像のサムネイルを押すと、表示用の画像を大きく出す。そこに `file_url`（表示用の画像）を保存するリンクを置く。
- 動画のサムネイルを押すと、`display_url`（圧縮した動画）を `<video>` で再生する。`file_url`（圧縮した動画）を保存するリンクも置く。
- PDF のサムネイルを押すと、`file_url`（PDF の写し）を保存する。
- 送った本人の画面では、処理の途中の添付はファイルのアイコンを読み込み中にし、失敗した添付はアイコンを ✕ にする（4 の「出せる添付」）。`expired` は 3 の文で出す。
- ほかの人の画面には、API と WebSocket が返す添付だけを出す。処理の途中と失敗の添付は、そもそも届かない（5.3）。
- `message.updated` を受けたら、一覧のそのメッセージを置き換える。一覧にないメッセージなら、新しいメッセージとして時刻の順に入れる。

## 8. ローカルとテスト

- ローカルの S3 は使わず、添付は `CHANNEL_LAYER_URL` と同じく、設定（`ATTACHMENTS_BUCKET`）がなければ使えない形にする。画面は添付のボタンを出さない。
- バックエンドの自動テストは、S3 と Step Functions の呼び出しを botocore の Stubber で置き換える。
- Lambda と動画の圧縮は、自分で作った画像、動画、PDF（と、わざと壊したファイル）で、フォルダごとにテストする。テストのデータはテストの中で作り（Pillow で画像、ffmpeg のテスト用の映像の入力で動画を作る）、リポジトリに置くなら自分で作ったものだけにする。
- イメージは、6.5 の Makefile の入口で、フォルダごとに手元の Docker で動かして確かめられる。
- 本物の AWS での流れ（検査、Step Functions、動画の圧縮のタスク、Slack の通知）は、stg で確かめる。

## 9. 料金の見込み

| 項目 | 見込み |
|---|---|
| S3 | 数 GB までなので月 1 USD 未満 |
| S3 のゲートウェイエンドポイント | 無料 |
| GuardDuty の S3 のマルウェア検査 | 12か月は無料の範囲（月 1,000 件、1 GB）。その後もこの使い方なら月 1 USD 未満 |
| Step Functions | 無料の範囲（月 4,000 回の遷移） |
| Lambda | 無料の範囲（月 40 万 GB 秒）。動画の圧縮は 3008 MB で1本 25 秒なら約 75 GB 秒で、月に数十本でも収まる |
| ECR（イメージ4つ） | ffmpeg の入ったイメージが大きく、合わせて 1 GB 前後で月 0.1 USD 前後 |
| Secrets Manager | 1つで月 0.4 USD |
| SNS と Amazon Q Developer | 無料の範囲 |

## 10. 作業の分け方

1つの PR で終わる大きさに分けた issue です。stg で動いたのを確かめてから、prd に広げます。ステートマシンは、人が stg のコンソールで流れ全体を作って確かめ（#240）、その定義を Terraform に取り込みます（#241）。それより前の AWS の issue（#228、#235）は、ステートマシンの外のリソースだけを作ります。

| issue | 作業 | 依存 |
|---|---|---|
| #223 | `Attachment` のモデル、メッセージの送信の `attachments` と署名付き POST、アップロードの完了の API、一覧の `attachments`、S3 と Step Functions の呼び出し（設定がなければ使わない） | なし |
| #226 | 内部の結果の API（添付ごと、何回も受ける）、`message.updated` の配信、処理の上限を過ぎた添付の扱い | #223 |
| #248 | 元のファイルを利用者に渡さず、処理のあとに消す方針に設計文書を直す | なし |
| #250 | API：ほかの人には処理の終わった添付だけを返し、元のファイルの URL を作らない | #223、#226、#248 |
| #227 | 画面：添付の選択、アップロードと進み具合、読み込み中と失敗の表示、サムネイル、表示用の画像、動画の再生 | #223、#226、#248、#250 |
| #259 | 画面：添付のボタンと本文の入力欄の不具合 | なし |
| #224 | Lambda の足場（`backend/ops/step-functions/`、`mk/lambda.mk`、CI）と、画像、動画と PDF のサムネイル、結果を知らせる関数 | なし |
| #234 | 動画の圧縮のコンテナ（`compress-video`） | #224 |
| #225 | stg の S3 のバケット、CORS、S3 のゲートウェイエンドポイント、GuardDuty の S3 のマルウェア検査 | なし |
| #239 | 検査を通っていない元のファイルを、バケットのポリシーで読めないようにする | #225 |
| #251 | stg の S3 のライフサイクルを `attachments/` の1日と、ほかの90日に分ける | #248 |
| #228 | stg の Lambda の関数、結果を知らせる Lambda、Secrets Manager、ALB の SG、WAF の `/api/internal/` のルール、ECS のタスクロールの権限（ステートマシンを除く） | #224、#225 |
| #235 | stg の動画の圧縮の ECS のタスク定義と、動かすためのリソース（ステートマシンを除く） | #234、#228 |
| #240 | 人が stg のコンソールでステートマシンの流れ全体を作って確かめる | #228、#235 |
| #261 | GuardDuty の検査の完了のイベントで添付ごとに実行を始め、検査の結果を待つループをなくす | #240 |
| #262 | 動画の圧縮を ECS のタスクから Lambda に変え、サムネイルも同じ関数で作る | #240 |
| #241 | コンソールで作ったステートマシンの定義と実行ロールを Terraform に取り込む | #228、#235、#261、#262 |
| #229 | stg の失敗の通知（EventBridge、SNS、Amazon Q Developer、Slack） | #228 |
| #270 | 人が stg の画面から、添付の種類ごとの処理を確かめる | なし |
| #230 | stg での流れ全体の確認と、prd への展開 | #227、#229、#270、#241 |
| #263 | 添付の処理の速度の改善の記録 | なし |
