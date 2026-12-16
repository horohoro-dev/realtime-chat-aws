# Step 6の添付ファイルの設計

作成日：2026-12-07
更新日：2026-12-16

[作業計画](../roadmap.md)のStep 6（添付ファイル）で作るものの仕様です。メッセージに画像、動画、PDFを添付でき、サムネイルが画面に出るところまでを作ります。画像と動画は画面で見るための小さいファイル（表示用）も作ります。処理の流れにStep Functionsを使う理由は[ADR-0009](../adr/0009-attachment-processing-step-functions.md)にあります。

料金はことわりのないかぎり確かめていない見込みです。作るissueでAWSの料金のページで確かめます。

## 1. 範囲

完了条件（作業計画から）：画像、動画、PDFを同時に添付でき、サムネイルが表示される。わざと壊れたファイルを送るとSlackに通知が来る。

作るもの：

- メッセージにファイルを4つまで添付する。送信のボタンを押した後にブラウザからS3に直接アップロードする（署名付きURL）
- GuardDutyのS3のマルウェア検査
- Step Functions：添付ファイルごとに検査の結果とファイルの種類で分け、失敗したら再試行し、結果をAPIに知らせる
- Lambda：画像の表示用とサムネイル、動画の表示用（圧縮）とサムネイル（1コマの切り出し）、PDFのサムネイル（1ページ目の画像化）
- 画面：添付の選択、アップロードの進み具合、サムネイル、表示用の画像と動画、送った本人への処理中と失敗の表示、表示用のファイル（PDFは写し）を保存するリンク
- 失敗の通知：Step Functionsの失敗 → EventBridge → SNS → Amazon Q Developer in chat applications → Slack

作らないもの：

- 添付ファイルの削除、メッセージの編集
- PDFの表示用のファイル（PDFは中身を変えずに渡し、保存して開く）
- 画像と動画の元のファイルを利用者に渡すこと（4の「元のファイルの扱い」）
- PDFのメタデータを捨てること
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

| 種類 | 受けるContent-Type | 大きさの上限 | サムネイル | 表示用 |
|---|---|---|---|---|
| 画像 | `image/jpeg`、`image/png`、`image/gif`、`image/webp` | 10 MB | 長い辺を400pxに縮め、WebPにする。GIFは1コマ目 | 長い辺を2048pxまで縮め（小さければそのまま）、WebPにする。GIFは1コマ目 |
| 動画 | `video/mp4`、`video/quicktime` | 100 MB | 1秒目（1秒より短ければ最初）の1コマを切り出し、画像と同じように縮める | H.264とAACのMP4。長い辺を1280pxまで縮める（小さければそのまま） |
| PDF | `application/pdf` | 20 MB | 1ページ目を画像にし、画像と同じように縮める | 作り直さない。検査を通った元のファイルを、中身を変えずに表示用の置き場所に写す |

- 1つのメッセージに4つまで。本文は添付があれば空でよい。
- 画像と動画は元のファイルを利用者に渡さない。表示にも保存にも、表示用のファイルを使う。
- 元のファイルは処理が終わったら消す（成功しても失敗しても）。サムネイルと表示用のファイルは、アップロードから90日で消す。90日を過ぎた添付は画面に「保存期間を過ぎたため表示できません」と出す。DBの添付の行は残し、どのメッセージに何が付いていたかは分かるようにする。
- 種類はブラウザが送るContent-Typeと、アップロードの後にS3で確かめたContent-Typeと大きさで決める。中身が種類と合わないファイル（拡張子だけ変えたものなど）は、Lambdaが読めずに失敗する。失敗は送った本人の画面に出し、Slackに通知する。これが完了条件の「わざと壊れたファイル」にあたる。
- サムネイルと表示用のファイルには元のファイルのメタデータ（写真のEXIFの位置情報、動画の撮影日時や場所など）を入れない。PDFは中身を変えないので、作者名などのメタデータが残る。
- ファイル名は画面に出すためだけにDBに残す（255文字まで）。S3のキーには使わない。
- 動画の圧縮の形（H.264、1280px）は、stgで画質、大きさ、かかる時間を見て、合わなければ変える。

## 4. データのモデル

`apps.rooms`に`Attachment`を足す。

| 項目 | 型 | 中身 |
|---|---|---|
| `id` | UUID | 主キー。S3のキーにも使う |
| `message` | Message | 添付したメッセージ。ルームと送った人はメッセージから分かる |
| `kind` | 文字列 | `image`、`video`、`pdf` |
| `content_type` | 文字列 | 受けたContent-Type |
| `size` | 整数 | バイト数 |
| `filename` | 文字列 | 元のファイル名（画面に出すだけ） |
| `status` | 文字列 | 下の表 |
| `display_status` | 文字列 | 表示用のファイルの状態。`none`（まだない、または作らない）、`ready`、`failed` |
| `scan_status` | 文字列 | GuardDutyの検査の結果。空（まだ届いていない）、`NO_THREATS_FOUND`、`THREATS_FOUND`、`UNSUPPORTED`、`ACCESS_DENIED`、`FAILED`。画面には返さない |
| `created_at` | 日時 | |

| `status` | 意味 |
|---|---|
| `uploading` | メッセージを作った。アップロードの完了を待っている |
| `processing` | アップロードを確かめた。検査とサムネイル作りの途中 |
| `ready` | サムネイルができた（画像は表示用も、PDFは表示用の置き場所への写しも） |
| `infected` | GuardDutyが脅威を見つけた。元のファイルは消した |
| `failed` | アップロードできなかった、検査できなかった、またはサムネイルを作れなかった |

`display_status`は`ready`の添付の表示用のファイルの状態です。画像はサムネイルと同じLambdaで作るので、`status`が`ready`になるときに`display_status`も`ready`になります。PDFも写しができた後に`status`と`display_status`を同時に`ready`にします。動画も圧縮とサムネイル作りを同じLambdaで行うので、`status`と`display_status`が同時に`ready`になります。作れなかったら`status`を`failed`にします。

90日を過ぎた添付は`status`にかかわらずAPIが`expired`として返す（DBの値は変えない）。

#### 出せる添付

`status`と`display_status`がどちらも`ready`の添付を「出せる添付」と呼ぶ。

| 添付の状態 | 送った本人の画面 | ほかの人の画面 |
|---|---|---|
| アップロードと処理の途中（`uploading`、`processing`、`ready`で`display_status`が`none`） | ファイルのアイコンを読み込み中にする。アップロードの間は進み具合も出す | 出さない |
| 出せる添付 | サムネイル。押すと表示用のファイル（7） | 送った本人と同じ |
| 失敗（`failed`、`infected`、`display_status`が`failed`） | ファイルのアイコンを ✕ にし、失敗したことが分かるようにする | 出さない（なかったものとして扱う） |
| `expired` | 「保存期間を過ぎたため表示できません」 | 出せる添付だったものだけ、送った本人と同じ |

- 本文が空で添付だけのメッセージは、出せる添付が1つできるまでほかの人にはメッセージごと出さない。添付がすべて失敗したら、ほかの人には出さないまま。
- 本文のあるメッセージはほかの人にも本文をすぐに出し、添付は出せるものから出す。

#### 元のファイルの扱い

- 元のファイル（`attachments/`の下）は、利用者に渡さない。署名付きGETのURLも作らない。
- Step Functionsが添付の処理を終えたら（成功しても失敗しても）元のファイルを消す（6.3）。
- `attachments/`は一時置き場として扱い、消し損ねたものとどのメッセージにも付かずに残ったものは、1日のライフサイクルで消す（6.1）。

S3のキー：

- 元のファイル：`attachments/<room_id>/<attachment_id>`
- サムネイル：`thumbnails/<room_id>/<attachment_id>.webp`
- 表示用：`display/<room_id>/<attachment_id>.webp`（画像）、`display/<room_id>/<attachment_id>.mp4`（動画）、`display/<room_id>/<attachment_id>.pdf`（PDFの写し）

## 5. API

### 5.1 メッセージの送信

`POST /api/rooms/<room_id>/messages/`の本文に`attachments`（4つまで）を足す。

- 本文：`{"body": "", "attachments": [{"filename": "a.png", "content_type": "image/png", "size": 12345}]}`
- 3の決まりに合わなければ400。
- メッセージと添付を`uploading`で作る。コミットの後にメッセージをWebSocketで配る（ほかの人への配り方は5.3）。
- 応答のメッセージの添付に、S3の署名付きPOSTを付ける。条件は、キー、`Content-Type`の一致、`content-length-range`（1から上限まで）、期限15分（100 MBの動画を遅い回線で送れるよう、長めにする）。署名付きPUTは大きさを制限できないので使わない。

  ```json
  {"id": "<uuid>", "status": "uploading", "upload": {"url": "...", "fields": {...}}}
  ```

### 5.2 アップロードの完了

`POST /api/rooms/<room_id>/messages/<message_id>/attachments/complete/`

- 本文：`{"uploaded": ["<uuid>", …], "failed": ["<uuid>", …]}`。画面がS3へのアップロードの成否を添付ごとに送る。
- 送った本人だけ。添付が`uploading`でなければ、その添付は何もしない（2回呼ばれても同じ結果になる）。
- `uploaded`の添付はS3の`ListObjectsV2`で、オブジェクトがあり、大きさが送信のときと同じかを確かめる（バケットのポリシーが、検査の前の`GetObject`と`HeadObject`を拒むため。Content-Typeは署名付きPOSTの条件で同じに限る）。合えば`processing`、合わなければ`failed`。`failed`の添付は`failed`にする。
- この呼び出しで`processing`にした添付のうち、検査の結果（`scan_status`）がすでにあるものは、コミットの後に添付ごとにStep Functionsの実行を始める（6.3）。検査の結果がまだない添付は検査の結果を受けるAPI（5.5）が始める。始められなかった添付は`failed`にしてログに残す。
- 同じメッセージの完了と検査の結果が同時に来ても実行を2回始めないよう、メッセージの行をロックする。
- 結果をWebSocketの`message.updated`で配る。

送信の途中で止まったとき（タブを閉じた、回線が切れた）は、完了が呼ばれず、添付は`uploading`のまま残る。メッセージの一覧のAPIは`uploading`のまま1時間を過ぎた添付を`failed`として返す。上がっていたファイルはどのメッセージにも表示されず、`attachments/`の1日のライフサイクルで消える。

### 5.3 メッセージの一覧と配信

メッセージのJSONに`attachments`を足す。

```json
{"id": "…", "kind": "video", "filename": "a.mp4", "size": 12345, "status": "ready",
 "display_status": "none",
 "thumbnail_url": "https://…", "display_url": "https://…", "file_url": "https://…"}
```

- `status`は4の表の値か`expired`。
- 返す添付は見る人で変える（4の「出せる添付」）。
  - 送った本人にはすべての添付を返す。
  - ほかの人には、出せる添付と、出せる添付だった`expired`だけを返す。本文が空で、ほかの人に返す添付が1つもないメッセージは、ほかの人の一覧に入れない。
  - この絞り込みはDBの問い合わせの条件で行う。取ってきた後に除くと、カーソルで区切ったページが短くなったり空になったりして、画面が古いメッセージを読み終えたと誤るため。
- URLは出せる添付にだけ付ける。元のファイル（`attachments/`）を指すURLは作らない。
  - `thumbnail_url`：サムネイル。
  - `display_url`：画像と動画の表示用のファイル。PDFには付けない。
  - `file_url`：保存するファイル。画像と動画は表示用のファイル、PDFは表示用の置き場所の写しを指す。`Content-Disposition: attachment`を付け、ブラウザで開かずに保存させる。保存するときのファイル名は、画像と動画は元のファイル名の拡張子を表示用のファイルの形式（`.webp`、`.mp4`）に変えたもの、PDFは元のファイル名のまま。
- 3つともS3の署名付きGETのURLで、期限は1時間。
- 画面はWebSocketの接続を1時間で張り直し、そのときに一覧を取り直すので、URLも新しくなる。
- 結果が出たら、WebSocketで次を配る。`message`はメッセージの一覧の1件と同じ形。

  ```json
  {"type": "message.updated", "message": {…}}
  ```

- WebSocketで配るメッセージ（送信のときの配信と`message.updated`）も、一覧と同じく見る人で変える。WebSocketの接続（consumer）がつないでいる人に合わせて添付を絞ってから送り、ほかの人に返すものがなければ送らない。
- ほかの人の画面では、本文が空のメッセージが、`message.updated`で初めて届くことがある。画面は一覧にないidの`message.updated`を、新しいメッセージとして時刻の順に入れる。

### 5.4 結果を受ける内部のAPI

`POST /api/internal/attachments/results/`

- 本文：`{"message_id": 1, "results": [{"id": "<uuid>", "status": "ready", "display_status": "ready"}, …]}`。`status`と`display_status`はどちらか片方だけでもよい。
- 1つのメッセージについて、添付ごとに何回も呼ばれる。
- `status`は`processing`から`ready`、`infected`、`failed`にだけ変える。`display_status`は`status`が`ready`の添付の`none`から`ready`か`failed`にだけ変える。それ以外の変化と、すでに同じ値のものは何もしない（Lambdaの再試行と、順番の入れ替わりに備える）。
- 何かが変わったときだけ、`message.updated`を配る。
- 呼ぶのは結果を知らせるLambdaだけ。ヘッダー`X-Internal-Token`の値をSecrets Managerの値と比べる（タイミングの差の出ない比べ方）。セッションとCSRFは使わない。
- CloudFrontからは届かないようにする。WAFのルールで`/api/internal/`を止め、Djangoでもトークンで確かめる。

### 5.5 検査の結果を受ける内部のAPI

`POST /api/internal/attachments/scan-results/`

- 本文：`{"key": "attachments/<room_id>/<attachment_id>", "scan_status": "NO_THREATS_FOUND"}`。`scan_status`は4の`scan_status`の空でない値。
- 呼ぶのは検査の結果を知らせるLambdaだけ（6.4）。認証は5.4と同じ`X-Internal-Token`。
- キーから添付を探す。キーの形が違うもの、添付がないもの、`scan_status`がすでに入っている添付は、ログに残して何もしない（EventBridgeとLambdaの再試行で、同じイベントが2回届くことがある）。`uploading`と`processing`以外の添付も記録しない。
- 添付が`processing`（アップロードの完了が済んでいる）なら、`scan_status`を記録し、コミットの後にその添付の実行を始める。`uploading`なら記録だけにし、アップロードの完了のAPIが始める。
- 5.2と同じく、メッセージの行をロックする。アップロードの完了と検査の結果のどちらが先に来ても、後に来た側が実行を1回だけ始める。
- 実行を始められなかった添付は`failed`にし、`message.updated`を配る。それ以外は画面に出す値が変わらないので配らない。
- 何もしなかったときも含めて204を返す。検査の結果のイベントが届かなかった添付は、処理の上限（6.7）を過ぎて`failed`として返る。

## 6. AWSの構成

### 6.1 S3

- バケット`rc-attachments-<env>`。パブリックアクセスはすべて止める。暗号化はSSE-S3。
- CORS：画面のオリジン（`APP_ORIGIN`）からの`POST`だけを許す。サムネイルと表示用のファイルは`<img>`と`<video>`で読むので、GETのCORSは要らない。
- バージョニングはしない。添付の削除の機能がなく、上書きもしない（キーは毎回新しいUUID）ため。
- バックアップ（[構成の全体像](architecture.md)の3.6でStep 6に回したもの）：取らない。添付を消す機能がなく、誤って消すのはTerraformの操作だけなので、バケットに`prevent_destroy`を付けて防ぐ。
- ライフサイクル：接頭辞ごとにルールを分ける。
  - `attachments/`（一時置き場）：作ってから1日で消す。処理の後にStep Functionsが消し損ねたもの、送信の途中で止まってどのメッセージにも付かないもの、署名付きPOSTの期限の間に上げ直されたもの（下の「上げ直し」）がこれで消える。動画の処理のやり直し（6.3）は1日より十分短く終わる。
  - `thumbnails/`と`display/`：作ってから90日で消す。
- 上げ直し：署名付きPOSTは期限の15分の間なら何回でも使えるので、送った本人は処理が終わって元のファイルが消えた後でも、同じキーにファイルを上げ直せる。上げ直したファイルはどこからも読まれず、利用者にも渡らないまま1日のライフサイクルで消える。GuardDutyはこのファイルも検査するので、検査の料金だけがかかる。
- バケットのポリシー：
  - HTTPS以外の通信を拒む。
  - `attachments/`の下（GuardDutyが検査する接頭辞）の`s3:GetObject`と`s3:GetObjectVersion`をタグ`GuardDutyMalwareScanStatus`が`NO_THREATS_FOUND`でなければ拒む（`s3:ExistingObjectTag/GuardDutyMalwareScanStatus`の`StringNotEquals`。タグがないときも拒む）。`HeadObject`の権限も`s3:GetObject`なので同じく拒まれる。文と操作はGuardDutyユーザーガイドの「Using tag-based access control (TBAC) with Malware Protection for S3」の例に合わせる。
  - 理由：署名付きPOSTは期限の15分の間なら何回でも使えるので、送った本人は検査が終わった後でも同じキーの元のファイルを差し替えられる。ポリシーがなければ、検査の後に差し替えた検査していない内容を処理のLambdaとPDFの写し（6.3）が読みうる。差し替えたファイルはGuardDutyが検査し直してタグを付け直すので、検査の前と、マルウェアと判定された後のファイルは、どの主体が読んでも403になる。
  - 同じ接頭辞でタグ`GuardDutyMalwareScanStatus`を付ける`s3:PutObject`、`s3:PutObjectTagging`、`s3:PutObjectVersionTagging`を拒む（`s3:RequestObjectTagKeys`）。ほかの主体がこのタグを付けると、検査していないファイルを読めるようになるため。資料の同じ例にある文。
  - GuardDutyの検査のロールはタグを付ける前に読み、タグを付けるので、`aws:PrincipalArn`の条件でこの2つの文から外す。処理のLambdaはStep Functionsが`NO_THREATS_FOUND`を確かめた後にだけ元のファイルを読むので、外さない。
  - サムネイル（`thumbnails/`）と表示用のファイル（`display/`）は検査しないので、これらの文の対象にしない。
- VPCにS3のゲートウェイエンドポイントを足し、プライベートサブネットのルートテーブルに付ける。プライベートサブネットのAPIのタスクがS3を読む通信をNATインスタンスに通さないため。ゲートウェイエンドポイントは料金がかからない。

### 6.2 GuardDutyのS3のマルウェア検査

- バケットごとの保護の計画（Malware Protection plan）をstgとprdのバケットに作る。GuardDutyの本体（ディテクター）を有効にしなくても使える。この場合、GuardDutyの検知の結果（finding）は作られず、検査の結果はEventBridgeと、オブジェクトのタグで受け取る。
- 検査の結果はEventBridgeの既定のイベントバスのイベント（`detail-type`が`GuardDuty Malware Protection Object Scan Result`）で受ける。ルールは`source`が`aws.guardduty`、`detail.s3ObjectDetails.bucketName`が添付のバケット、`detail.s3ObjectDetails.objectKey`が`attachments/`で始まるものを、検査の結果を知らせるLambda（6.4）に送る。Lambdaはキー（`objectKey`）と結果（`detail.scanResultDetails.scanResultStatus`）をAPI（5.5）に送る。イベントの形はGuardDutyユーザーガイドの「Monitoring S3 object scans with Amazon EventBridge」の例に合わせる。
- 検査するのは`attachments/`の下だけ。サムネイルと表示用のファイルは検査しない。
- 検査の結果のタグ（`GuardDutyMalwareScanStatus`）を付ける設定にする。値は`NO_THREATS_FOUND`、`THREATS_FOUND`、`UNSUPPORTED`、`ACCESS_DENIED`、`FAILED`。タグはバケットのポリシー（6.1）で検査の前のファイルを読ませないために使う。処理の流れはタグではなくイベントの結果で分ける。
- GuardDutyが使うIAMロール（オブジェクトを読み、タグを付ける）を作る。
- 上限：検査できるオブジェクトは100 GBまで。添付の上限（100 MB）はこれより十分小さい。
- 料金：アカウントとリージョンごとに毎月1,000件と1 GBまでは12か月無料。超えた分は検査したデータ量（バージニア北部で1 GBあたり0.09 USD）とオブジェクトの数で請求される。東京の単価は作るissueで確かめる。

### 6.3 Step Functions

標準のワークフロー（Standard）を1つ、環境ごとに作る（`rc-attachments-<env>`）。実行は添付ごとに1回で、実行の名前は添付のidにする（同じ名前の2回目の実行は、ステートマシンが拒む）。入力は`{"message_id": 1, "attachment": {"id": "…", "kind": "image", "key": "…"}, "scan_status": "NO_THREATS_FOUND"}`。`scan_status`はAPIが記録した検査の結果（5.5）。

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

- PDFの写しは`TaggingDirective`を`REPLACE`にして、検査の結果のタグを写さない。`display/`は検査の対象ではなく、タグを持たせる意味がないため。
- 元のファイルを消すのに失敗しても、添付の結果は変えずに先へ進む（Catch）。残ったファイルは`attachments/`の1日のライフサイクルで消える。
- 動画の関数は1回が最長900秒（Lambdaの上限）。一時的なエラーで2回やり直しても、APIが処理中の添付を失敗として扱うまでの時間（6.7の処理の上限、1時間）より短い。

- ExpressではなくStandardにするのは、動画の圧縮を待つ時間が5分を超えうることと、実行の履歴をコンソールで図として見せるため。料金は状態の遷移の数で決まり、毎月4,000回まで無料（期限なし）、超えると1,000回あたり0.025 USD。検査の結果を待つループがないので、1つの添付で10回ほどになり、この使い方なら無料の範囲に収まる見込み。
- 実行を始めるのはDjangoのAPI（アップロードの完了のAPIと、検査の結果を受けるAPIのうち、後に来た側）。ECSのタスクロールにこのステートマシンの`states:StartExecution`だけを許す。
- ステートマシンの実行ロール（`rc-attachments-state-machine-<env>`。`infra/modules/aws/iam_role`）には、4つの関数の`lambda:InvokeFunction`（別名`current`を付けたARN）と、S3について`attachments/`の`s3:DeleteObject`、PDFの写しのための`attachments/`の`s3:GetObject`と`display/`の`s3:PutObject`を許す。タグは読まないので、`s3:GetObjectTagging`は許さない。

ステートマシンの定義の持ち方：

- 定義（ASLのJSON）は`infra/modules/aws/step_functions/attachments.asl.json`に置く。Terraformは`templatefile()`で読み、変数は`env`と`account_id`だけにする。アカウントIDはリポジトリに書かず、`data "aws_caller_identity"`から渡す。
- LambdaのARNやバケットの名前は変数を埋めた文字列で書く（例：`arn:aws:lambda:ap-northeast-1:${account_id}:function:rc-compress-image-${env}:current`）。Terraformのリソースの参照にはしない。
- `templatefile()`は`${...}`と`%{...}`を変数と命令として読む。JSONataの`{% ... %}`はそのまま書ける。定義に`${`や`%{`をそのまま書くときは、`$${`、`%%{`と書く。

流れを変えるときは、stgではコンソールで直し、Terraformはprdへの展開に使う。

1. stgのコンソールのWorkflow Studioで定義を直して保存し、画面から添付を送って確かめる。
2. コンソールの定義をコピーして`attachments.asl.json`に上書きする。アカウントIDを`${account_id}`に、`stg`を`${env}`に置き換える（Lambdaの関数名、バケットの名前、`CopySource`の式の中）。
3. 手元でstgのplanを動かし、ステートマシンに差分が出ないことを確かめる。差分が出たら、置き換えの漏れか、写していない変更がある。
4. PRをdevelopにマージする。prdにはmainに入れた後にmainからapplyして展開する。

1で保存してから4でdevelopに入るまでの間にstgをapplyすると、コンソールの変更がファイルの古い定義に戻る。stgのplanでステートマシンの`definition`に覚えのない差分が出たら、applyせずに2を先にする。

### 6.4 Lambda

| 名前 | 動く場所 | 中身 |
|---|---|---|
| `rc-compress-image-<env>` | Lambda | Pillowで表示用（2048px）とサムネイル（400px）を作り、どちらもWebPにする。EXIFの向きを画素に反映してから、メタデータを捨てる |
| `rc-compress-video-<env>` | Lambda | 元の動画を`/tmp`にダウンロードする。ffmpegで1コマを切り出してPillowでサムネイルを作り、同じファイルをH.264とAACのMP4に圧縮し（長い辺1280px、`-movflags +faststart`、メタデータを捨てる）、両方をS3に置く |
| `rc-thumbnail-pdf-<env>` | Lambda | pypdfium2で1ページ目を画像にし、Pillowで縮める |
| `rc-notify-result-<env>` | Lambda（VPCの中） | 結果を内部向けのAPIに送る |
| `rc-scan-result-<env>` | Lambda（VPCの中） | EventBridgeからGuardDutyの検査の結果のイベントを受け、内部向けのAPI（5.5）に送る |

- すべてPython、x86_64、コンテナイメージにそろえる。既存のECSのタスク、`mk/aws.mk`のビルド（`linux/amd64`）と同じにし、ビルド、ECRへの登録、デプロイを1つの仕組みで済ませるため。
- サムネイルと表示用のファイルを作るLambdaはVPCの外に置く。S3にしか触らないので、NATを通さずに済む。
- 結果を知らせるLambdaと検査の結果を知らせるLambdaはVPCの中（プライベートサブネット）に置き、内部向けのALBにHTTPSで送る。2つは同じSG（`rc-notify-result-<env>`）とトークンのシークレットを使い、ALBのSGにこのSGからの443を足す。トークンはSecrets ManagerからNATインスタンスを通って読む。実行ロールは関数ごとに分ける。
- 検査の結果を知らせるLambdaは、EventBridgeから非同期で呼ばれる。APIが5xxを返すか応えないとき、4xxを返したときは、例外を投げてLambdaの非同期呼び出しの再試行（既定で2回）に任せる。夜間にAPIを止めている間（6.7）は届かないが、その間はメッセージを送れないので、新しい検査も起きない。
- Lambdaの関数の作成と、イメージと設定の更新は、デプロイのワークフローが`lambroll deploy`で行う（[アプリのデプロイ](cicd/app-deploy.md)の「Lambdaの関数」、[ADR-0013](../adr/0013-lambda-functions-with-lambroll.md)）。Terraformは関数を作らない。Step FunctionsとEventBridgeは別名`current`を呼ぶ。

動画の関数：

- 圧縮をLambdaで行う理由は[ADR-0009](../adr/0009-attachment-processing-step-functions.md)にある。1回が15分までなので、長くてビットレートの低い動画（100 MBで1時間の画面の録画など）は圧縮に失敗し、送った本人の画面で ✕ になる。動画の長さの上限は設けない。
- メモリは3008 MB（約1.7 vCPU。このアカウントの関数のメモリの上限）、時間の上限は900秒、`/tmp`は2048 MBから始め、stgで圧縮にかかる時間を測って見直す。`/tmp`には元の動画と圧縮した動画を置く。
- ffmpegの時間の上限（`compress.py`の`FFMPEG_TIMEOUT_SECONDS`）は780秒にし、ダウンロード、サムネイル、アップロードの分を残す。
- サムネイルと表示用の動画を両方作れたときだけS3に置く。ffmpegが動画を読めない、または圧縮できないときは`UnreadableFileError`を投げ、Step Functionsはやり直さない。S3の読み書きの失敗はbotocoreの例外のまま投げる。
- 実行ロール（`rc-compress-video-<env>`）に許すのは、このバケットの`attachments/`の読み取り、`thumbnails/`と`display/`への書き込み、この関数のロググループへの書き込みだけ。

ライセンス：

- ffmpegはLGPLかGPLのバイナリで、リポジトリには入れず、コンテナイメージのビルドのときに取ってくる。コマンドとして使うだけなので、`THIRD_PARTY_NOTICES.md`に使っていることを書く。PDFにはAGPLのPyMuPDFは使わず、pypdfium2（Apache-2.0かBSD-3-Clause）を使う。
- ffmpegを取ってくるDockerfileの層はコードを写す層より前に置き、版とチェックサムを固定する。CIのビルドは`docker/build-push-action`のGitHub Actionsのキャッシュ（`cache-from`と`cache-to`の`type=gha`）を使い、ffmpegの版を変えないかぎり取り直さない。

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

- フォルダの名前はECRのリポジトリ（`rc-<フォルダ名>-<env>`）とLambdaの関数の名前にそのまま使う。`mk/aws.mk`がMakefileのあるフォルダの名前からリポジトリの名前を作るため。
- それぞれのフォルダに`Dockerfile`、`Makefile`、`pyproject.toml`、`uv.lock`、コード、`tests/`を置く。依存（Pillow、pypdfium2など）はフォルダごとに持つ。ruffの設定は`backend/pyproject.toml`を`extend`で引き継ぐ。
- Makefileは次の形にし、フォルダの中で`make build-image ENV=stg`などを動かせるようにする。

  ```make
  ROOT_DIR := ../../../../
  include $(ROOT_DIR)mk/aws.mk
  include $(ROOT_DIR)mk/lambda.mk
  ```

- `mk/lambda.mk`にはLambdaのイメージを手元で動かす入口を置く。Lambdaのベースイメージに入っているRuntime Interface Emulatorで`make run-local`がコンテナを起動し、`make invoke-local EVENT=<JSON のファイル>`が関数を呼ぶ。
- `compress-video`のMakefileには手元の動画のファイルをイメージの中のffmpegで圧縮して結果を確かめる入口（`make compress-local`）と、イメージの中のffmpegでテストを動かす入口（`make test-image`）も置く。
- 処理の中身（画像を縮める、動画を圧縮する）は、S3を読み書きする部分と分け、手元のファイルでテストできるようにする。
- CIではフォルダごとにruffとpytestを動かし、イメージのビルドを確かめる。

### 6.6 失敗の通知

- EventBridgeのルールでステートマシンの実行の状態が`FAILED`、`TIMED_OUT`、`ABORTED`になったものを、SNSのトピック`rc-alerts-<env>`に送る。
- SNSからAmazon Q Developer in chat applicationsでSlackのチャンネルに送る。Slackのワークスペースとチャンネルをつなぐ操作は最初の1回だけ人がコンソールで行い、ワークスペースとチャンネルのIDはSSMパラメータストアに置き、Terraformが読む（[手順](../operations/slack-alerts.md)）。このSNSのトピックはStep 7のCloudWatchのアラームでも使う。

### 6.7 夜間と休日

- 止めている間（3:00〜12:00）はAPIがないので、メッセージを送れず、新しい処理は始まらない。
- 3:00の直前に始まった処理は、結果を知らせるLambdaがAPIに届かず、再試行の後に失敗する。添付は`processing`のまま残る。この場合もSlackに通知が来る。
- メッセージの一覧のAPIは、送信からアップロードの上限（1時間）と処理の上限（1時間）を足した時間を過ぎても`processing`の添付を`failed`として返す。動画で`display_status`が`none`のままのものは、`display_status`を`failed`として返す。処理の上限は動画の圧縮のやり直しを含む最長の時間（6.3）より長くする。
- 3:00の直前に始まった処理は、表示用のファイルとサムネイルができても結果をAPIに知らせられず、元のファイルも消える。その添付は送り直さないかぎり出せないままになる。夜間に送ることはまれで、送り直せば済むので、この扱いでよいとする。

### 6.8 処理にかかる時間

ほかの人の画面にサムネイルが出るまでの時間は、主にGuardDutyの検査の時間と、Lambdaのコールドスタート（しばらく使われていなかったときの初めの1回）で決まる。どちらもAWSの資料に目安がないので、stgで画像、動画、PDFごとに測る。Lambdaのコールドスタートをなくす設定（プロビジョニングされた同時実行）は常に料金がかかるので使わない。

検査の結果はEventBridgeのイベントで受け、届いた時点で処理を始める（5.5）。オブジェクトのタグを5秒ごとに読んで待つ形では、stgの実行9（6.4 MBの画像）の合計7.7秒のうち5.05秒が待ちだった。検査の結果を知らせるLambdaのコールドスタートと、VPCの中からAPIに届くまでの時間が、その代わりに足される。

動画は、圧縮が終わるまでどの画面にも出ないので、圧縮の時間がそのまま待ちになる。ECSのタスクで圧縮していたときのstgの実行11（58.6 MB）では、`CompressVideo`の71.7秒のうち、ダウンロード、圧縮、アップロードは19.6秒で、残りはFargateの準備と後片付けだった（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。Lambdaで同じ大きさの動画を送り、合計の時間と`CompressVideo`の時間を測って、関数のメモリと圧縮の設定を見直す。カメラで撮った映像、4K、HEVCは、テスト用の映像より圧縮に時間がかかる。

## 7. 画面

- チャットの送信欄に、添付のボタンを足す。選んだファイルは、3の決まりを画面でも確かめ、送信欄に並べる。
- 送信のボタンを押すと、メッセージの送信のAPIを呼び、すぐに一覧にメッセージを出す。そのあと添付ごとにS3へ並列にアップロードし、進み具合を出す。送った本人の画面では、アップロードの間とサーバーの処理の間、ファイルのアイコンを読み込み中にする（アップロードの間は進み具合も出す）。
- アップロードが終わったら（失敗したものも含めて）、完了のAPIを呼ぶ。
- メッセージの添付はサムネイルを並べて出す。動画とPDFはサムネイルに種類の印を付ける。
- 画像のサムネイルを押すと、表示用の画像を大きく出す。そこに`file_url`（表示用の画像）を保存するリンクを置く。
- 動画のサムネイルを押すと、`display_url`（圧縮した動画）を`<video>`で再生する。`file_url`（圧縮した動画）を保存するリンクも置く。
- PDFのサムネイルを押すと、`file_url`（PDFの写し）を保存する。
- 送った本人の画面では、処理の途中の添付はファイルのアイコンを読み込み中にし、失敗した添付はアイコンを ✕ にする（4の「出せる添付」）。`expired`は3の文で出す。
- ほかの人の画面には、APIとWebSocketが返す添付だけを出す。処理の途中と失敗の添付はそもそも届かない（5.3）。
- `message.updated`を受けたら、一覧のそのメッセージを置き換える。一覧にないメッセージなら、新しいメッセージとして時刻の順に入れる。

## 8. ローカルとテスト

- ローカルのS3は使わず、添付は`CHANNEL_LAYER_URL`と同じく設定（`ATTACHMENTS_BUCKET`）がなければ使えない形にする。画面は添付のボタンを出さない。
- バックエンドの自動テストはS3とStep Functionsの呼び出しをbotocoreのStubberで置き換える。
- Lambdaと動画の圧縮は、自分で作った画像、動画、PDF（と、わざと壊したファイル）で、フォルダごとにテストする。テストのデータはテストの中で作り（Pillowで画像、ffmpegのテスト用の映像の入力で動画を作る）、リポジトリに置くなら自分で作ったものだけにする。
- イメージは6.5のMakefileの入口で、フォルダごとに手元のDockerで動かして確かめられる。
- 本物のAWSでの流れ（検査、Step Functions、動画の圧縮のタスク、Slackの通知）は、stgで確かめる。

## 9. 料金の見込み

| 項目 | 見込み |
|---|---|
| S3 | 数GBまでなので月1 USD未満 |
| S3のゲートウェイエンドポイント | 無料 |
| GuardDutyのS3のマルウェア検査 | 12か月は無料の範囲（月1,000件、1 GB）。その後もこの使い方なら月1 USD未満 |
| Step Functions | 無料の範囲（月4,000回の遷移） |
| Lambda | 無料の範囲（月40万GB秒）。動画の圧縮は3008 MBで1本25秒なら約75 GB秒で、月に数十本でも収まる |
| ECR（イメージ4つ） | ffmpegの入ったイメージが大きく、合わせて1 GB前後で月0.1 USD前後 |
| Secrets Manager | 1つで月0.4 USD |
| SNSとAmazon Q Developer | 無料の範囲 |

## 10. 作業の分け方

1つのPRで終わる大きさに分けたissueです。stgで動いたのを確かめてから、prdに広げます。ステートマシンは人がstgのコンソールで流れ全体を作って確かめ（#240）、その定義をTerraformに取り込みます（#241）。それより前のAWSのissue（#228、#235）は、ステートマシンの外のリソースだけを作ります。

| issue | 作業 | 依存 |
|---|---|---|
| #223 | `Attachment`のモデル、メッセージの送信の`attachments`と署名付きPOST、アップロードの完了のAPI、一覧の`attachments`、S3とStep Functionsの呼び出し（設定がなければ使わない） | なし |
| #226 | 内部の結果のAPI（添付ごと、何回も受ける）、`message.updated`の配信、処理の上限を過ぎた添付の扱い | #223 |
| #248 | 元のファイルを利用者に渡さず、処理のあとに消す方針に設計文書を直す | なし |
| #250 | API：ほかの人には処理の終わった添付だけを返し、元のファイルのURLを作らない | #223、#226、#248 |
| #227 | 画面：添付の選択、アップロードと進み具合、読み込み中と失敗の表示、サムネイル、表示用の画像、動画の再生 | #223、#226、#248、#250 |
| #259 | 画面：添付のボタンと本文の入力欄の不具合 | なし |
| #224 | Lambdaの足場（`backend/ops/step-functions/`、`mk/lambda.mk`、CI）と、画像、動画とPDFのサムネイル、結果を知らせる関数 | なし |
| #234 | 動画の圧縮のコンテナ（`compress-video`） | #224 |
| #225 | stgのS3のバケット、CORS、S3のゲートウェイエンドポイント、GuardDutyのS3のマルウェア検査 | なし |
| #239 | 検査を通っていない元のファイルを、バケットのポリシーで読めないようにする | #225 |
| #251 | stgのS3のライフサイクルを`attachments/`の1日と、ほかの90日に分ける | #248 |
| #228 | stgのLambdaの関数、結果を知らせるLambda、Secrets Manager、ALBのSG、WAFの`/api/internal/`のルール、ECSのタスクロールの権限（ステートマシンを除く） | #224、#225 |
| #235 | stgの動画の圧縮のECSのタスク定義と、動かすためのリソース（ステートマシンを除く） | #234、#228 |
| #240 | 人がstgのコンソールでステートマシンの流れ全体を作って確かめる | #228、#235 |
| #261 | GuardDutyの検査の完了のイベントで添付ごとに実行を始め、検査の結果を待つループをなくす | #240 |
| #262 | 動画の圧縮をECSのタスクからLambdaに変え、サムネイルも同じ関数で作る | #240 |
| #241 | コンソールで作ったステートマシンの定義と実行ロールをTerraformに取り込む | #228、#235、#261、#262 |
| #229 | stgの失敗の通知（EventBridge、SNS、Amazon Q Developer、Slack） | #228 |
| #270 | 人がstgの画面から、添付の種類ごとの処理を確かめる | なし |
| #230 | stgでの流れ全体の確認と、prdへの展開 | #227、#229、#270、#241 |
| #263 | 添付の処理の速度の改善の記録 | なし |
