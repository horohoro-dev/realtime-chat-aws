# Step 6 の添付ファイルの設計

作成日：2026-12-07

[作業計画](../roadmap.md)の Step 6（添付ファイル）で作るものの仕様です。メッセージに画像、動画、PDF を添付でき、サムネイルが画面に出るところまでを作ります。処理の流れに Step Functions を使う理由は [ADR-0009](../adr/0009-attachment-processing-step-functions.md) にあります。

料金は、ことわりのないかぎり確かめていない見込みです。作る issue で AWS の料金のページで確かめます。

## 1. 範囲

完了条件（作業計画から）：画像、動画、PDF を同時に添付でき、サムネイルが表示される。わざと壊れたファイルを送ると Slack に通知が来る。

作るもの：

- メッセージに、ファイルを4つまで添付する。送信のボタンを押した後に、ブラウザから S3 に直接アップロードする（署名付き URL）
- GuardDuty の S3 のマルウェア検査
- Step Functions：1つのメッセージの添付ファイルを並列に処理し、ファイルの種類で分け、失敗したら再試行し、最後に API に結果を知らせる
- Lambda：画像の縮小、動画の1コマの切り出し、PDF の1ページ目の画像化
- 画面：添付の選択、アップロードの進み具合、サムネイル、処理中と失敗の表示、元のファイルを開くリンク
- 失敗の通知：Step Functions の失敗 → EventBridge → SNS → Amazon Q Developer in chat applications → Slack

作らないもの：

- 添付ファイルの削除、メッセージの編集
- 動画の変換と再生のための加工（[作業計画](../roadmap.md)の「余力があればやること」）
- プロフィールのアイコン画像
- 添付ファイルの検索、一覧の画面
- 添付ファイルの別のリージョンやアカウントへの写し

## 2. 全体の流れ

```
ブラウザ
  | 1. メッセージの送信（POST /api/rooms/<id>/messages/、添付の名前、種類、大きさ）
  |    → メッセージができ、添付ごとの署名付き POST を受け取る。ほかの人の画面には「送信中」で出る
  | 2. S3 に直接アップロード（ファイルごと、並列）
  | 3. アップロードの完了（POST /api/rooms/<id>/messages/<message_id>/attachments/complete/）
  v
Django（ECS）── 3 の後 ──> Step Functions の実行を始める（1つのメッセージに1回）
  |                         |
  | WebSocket で「処理中」   | Map（添付ファイルごとに並列）
  |                         |   ├ GuardDuty の検査の結果を待つ（オブジェクトのタグ）
  |                         |   ├ 結果で分ける：脅威あり → 危険として終える
  |                         |   └ 種類で分ける：画像 / 動画 / PDF の Lambda → サムネイルを S3 に置く
  |                         v
  |<── 4. 結果を知らせる Lambda（VPC の中）が、内部向けの API に結果を送る
  |
  | WebSocket で「サムネイルができた」「失敗した」を配る
  v
ブラウザ（サムネイルは署名付き GET の URL で S3 から読む）

S3 にオブジェクトができる → GuardDuty が検査し、オブジェクトにタグを付ける（3 と並行して動く）
Step Functions の実行が失敗 → EventBridge → SNS → Amazon Q Developer → Slack
```

## 3. 添付ファイルの決まり

| 種類 | 受ける Content-Type | 大きさの上限 | サムネイルの作り方 |
|---|---|---|---|
| 画像 | `image/jpeg`、`image/png`、`image/gif`、`image/webp` | 10 MB | 長い辺を 400px に縮め、WebP にする。GIF は1コマ目 |
| 動画 | `video/mp4`、`video/quicktime` | 100 MB | 1秒目（1秒より短ければ最初）の1コマを切り出し、画像と同じように縮める |
| PDF | `application/pdf` | 20 MB | 1ページ目を画像にし、画像と同じように縮める |

- 1つのメッセージに4つまで。本文は、添付があれば空でよい。
- 元のファイルとサムネイルは、アップロードから90日で消す。90日を過ぎた添付は、画面に「保存期間を過ぎたため表示できません」と出す。DB の添付の行は残し、どのメッセージに何が付いていたかは分かるようにする。
- 種類は、ブラウザが送る Content-Type と、アップロードの後に S3 で確かめた Content-Type と大きさで決める。中身が種類と合わないファイル（拡張子だけ変えたものなど）は、Lambda が読めずに失敗する。失敗は「処理できなかった」として画面に出し、Slack に通知する。これが完了条件の「わざと壊れたファイル」にあたる。
- ファイル名は、画面に出すためだけに DB に残す（255文字まで）。S3 のキーには使わない。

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
| `created_at` | 日時 | |

| `status` | 意味 | 画面 |
|---|---|---|
| `uploading` | メッセージを作った。アップロードの完了を待っている | 送った本人：手元のファイルのプレビューと進み具合。ほかの人：「送信中」 |
| `processing` | アップロードを確かめた。検査とサムネイル作りの途中 | 「処理中」 |
| `ready` | サムネイルができた | サムネイルと元のファイルへのリンク |
| `infected` | GuardDuty が脅威を見つけた。元のファイルは消した | 「危険なファイルのため表示できません」 |
| `failed` | アップロードできなかった、検査できなかった、またはサムネイルを作れなかった | 「送信できませんでした」か「処理できませんでした」。検査を通ったものだけ、元のファイルへのリンク |

90日を過ぎた添付は、`status` にかかわらず API が `expired` として返す（DB の値は変えない）。

S3 のキー：

- 元のファイル：`attachments/<room_id>/<attachment_id>`
- サムネイル：`thumbnails/<room_id>/<attachment_id>.webp`

## 5. API

### 5.1 メッセージの送信

`POST /api/rooms/<room_id>/messages/` の本文に `attachments`（4つまで）を足す。

- 本文：`{"body": "", "attachments": [{"filename": "a.png", "content_type": "image/png", "size": 12345}]}`
- 3 の決まりに合わなければ 400。
- メッセージと、添付を `uploading` で作る。コミットの後に、メッセージを WebSocket で配る。
- 応答のメッセージの添付に、S3 の署名付き POST を付ける。条件は、キー、`Content-Type` の一致、`content-length-range`（1 から上限まで）、期限15分（100 MB の動画を遅い回線で送れるよう、長めにする）。署名付き PUT は大きさを制限できないので使わない。

  ```json
  {"id": "<uuid>", "status": "uploading", "upload": {"url": "...", "fields": {...}}}
  ```

### 5.2 アップロードの完了

`POST /api/rooms/<room_id>/messages/<message_id>/attachments/complete/`

- 本文：`{"uploaded": ["<uuid>", …], "failed": ["<uuid>", …]}`。画面が、S3 へのアップロードの成否を添付ごとに送る。
- 送った本人だけ。添付が `uploading` でなければ、その添付は何もしない（2回呼ばれても同じ結果になる）。
- `uploaded` の添付は、S3 の `HeadObject` で、オブジェクトがあり、大きさと Content-Type が送信のときと同じかを確かめる。合えば `processing`、合わなければ `failed`。`failed` の添付は `failed` にする。
- `processing` が1つでもあれば、コミットの後に Step Functions の実行を始める。実行の名前はメッセージの id にし、同じメッセージで2回始めることを防ぐ。始められなかったときは、それらを `failed` にしてログに残す。
- 結果を WebSocket の `message.updated` で配る。

送信の途中で止まったとき（タブを閉じた、回線が切れた）は、完了が呼ばれず、添付は `uploading` のまま残る。メッセージの一覧の API は、`uploading` のまま1時間を過ぎた添付を `failed`（送信できませんでした）として返す。上がっていたファイルは、どのメッセージにも表示されず、90日のライフサイクルで消える。

### 5.3 メッセージの一覧と配信

メッセージの JSON に `attachments` を足す。

```json
{"id": "…", "kind": "image", "filename": "a.png", "size": 12345, "status": "ready",
 "thumbnail_url": "https://…", "file_url": "https://…"}
```

- `status` は 4 の表の値か `expired`。
- `thumbnail_url` は `ready` のとき、`file_url` は `ready` と、検査を通った `failed` のときだけ付ける。どちらも S3 の署名付き GET の URL で、期限は1時間。`file_url` は `Content-Disposition: attachment` を付け、ブラウザで開かずに保存させる。
- 画面は WebSocket の接続を1時間で張り直し、そのときに一覧を取り直すので、URL も新しくなる。
- 結果が出たら、WebSocket で次を配る。`message` はメッセージの一覧の1件と同じ形。

  ```json
  {"type": "message.updated", "message": {…}}
  ```

### 5.4 結果を受ける内部の API

`POST /api/internal/attachments/results/`

- 本文：`{"message_id": 1, "results": [{"id": "<uuid>", "status": "ready"}, …]}`
- 呼ぶのは、結果を知らせる Lambda だけ。ヘッダー `X-Internal-Token` の値を、Secrets Manager の値と比べる（タイミングの差の出ない比べ方）。セッションと CSRF は使わない。
- 同じ結果を2回受けても、状態が同じなら何もしない（Lambda の再試行に備える）。
- CloudFront からは届かないようにする。WAF のルールで `/api/internal/` を止め、Django でもトークンで確かめる。

## 6. AWS の構成

### 6.1 S3

- バケット `rc-attachments-<env>`。パブリックアクセスはすべて止める。暗号化は SSE-S3。
- CORS：画面のオリジン（`APP_ORIGIN`）からの `POST` だけを許す。サムネイルは `<img>` で読むので、GET の CORS は要らない。
- バージョニングはしない。添付の削除の機能がなく、上書きもしない（キーは毎回新しい UUID）ため。
- バックアップ（[構成の全体像](architecture.md)の 3.6 で Step 6 に回したもの）：取らない。添付を消す機能がなく、誤って消すのは Terraform の操作だけなので、バケットに `prevent_destroy` を付けて防ぐ。
- ライフサイクル：バケットのすべてのオブジェクト（元のファイルとサムネイル）を、作ってから90日で消す。送信の途中で止まって、どのメッセージにも表示されないファイルも、これで消える。

### 6.2 GuardDuty の S3 のマルウェア検査

- バケットごとの保護の計画（Malware Protection plan）を、stg と prd のバケットに作る。GuardDuty の本体（ディテクター）を有効にしなくても使える。この場合、GuardDuty の検知の結果（finding）は作られず、検査の結果は EventBridge と、オブジェクトのタグで受け取る。
- 検査するのは `attachments/` の下だけ。サムネイルは検査しない。
- 検査の結果のタグ（`GuardDutyMalwareScanStatus`）を付ける設定にする。値は `NO_THREATS_FOUND`、`THREATS_FOUND`、`UNSUPPORTED`、`ACCESS_DENIED`、`FAILED`。
- GuardDuty が使う IAM ロール（オブジェクトを読み、タグを付ける）を作る。
- 上限：検査できるオブジェクトは 100 GB まで。添付の上限（100 MB）はこれより十分小さい。
- 料金：アカウントとリージョンごとに、毎月 1,000 件と 1 GB までは12か月無料。超えた分は、検査したデータ量（バージニア北部で 1 GB あたり 0.09 USD）とオブジェクトの数で請求される。東京の単価は作る issue で確かめる。

### 6.3 Step Functions

標準のワークフロー（Standard）を1つ、環境ごとに作る（`rc-attachments-<env>`）。入力は `{"message_id": 1, "attachments": [{"id": "…", "kind": "image", "key": "…"}]}`。

```
Map（添付ごと、同時に4つまで）
  ├ タグを読む（S3 の GetObjectTagging。SDK の統合で Lambda を使わない）
  ├ Choice：タグがまだない → Wait 5秒 → タグを読む（最大5分。超えたら failed）
  ├ Choice：THREATS_FOUND → 元のファイルを消す（S3 の DeleteObject）→ infected
  │         NO_THREATS_FOUND 以外 → failed
  ├ Choice：kind ごとに画像 / 動画 / PDF の Lambda（Retry：一時的なエラーを2回まで）
  └ Catch：Lambda の失敗 → failed
結果を知らせる Lambda（Retry：API が応えないときに、間をあけて数回）
Choice：failed か infected が1つでもある → Fail（実行を失敗にして、Slack に通知させる）
```

- Express ではなく Standard にするのは、検査の結果を待つ時間が5分を超えうることと、実行の履歴をコンソールで図として見せるため。料金は状態の遷移の数で決まり、毎月 4,000 回まで無料（期限なし）、超えると 1,000 回あたり 0.025 USD。1つの添付で 10 回ほどなので、この使い方なら無料の範囲に収まる見込み。
- 実行を始めるのは Django の API。ECS のタスクロールに、このステートマシンの `states:StartExecution` だけを許す。

### 6.4 Lambda

| 関数 | 中身 | 形 |
|---|---|---|
| `rc-thumb-image-<env>` | Pillow で縮めて WebP にする | コンテナイメージ |
| `rc-thumb-video-<env>` | ffmpeg で1コマを切り出し、Pillow で縮める。動画は署名付き GET の URL から ffmpeg が直接読み、全体を `/tmp` に落とさない | コンテナイメージ |
| `rc-thumb-pdf-<env>` | pypdfium2 で1ページ目を画像にし、Pillow で縮める | コンテナイメージ |
| `rc-attachments-notify-<env>` | Step Functions の結果を、内部向けの API に送る | コンテナイメージ |

- 4つとも Python、arm64、コンテナイメージにそろえる。ビルド、ECR への登録、デプロイを1つの仕組みで済ませるため。ソースは `lambda/` に置き、CI で lint とテストを動かす。
- サムネイルの3つは VPC の外に置く。S3 にしか触らないので、NAT を通さずに済む。
- 結果を知らせる Lambda だけ VPC の中（プライベートサブネット）に置き、内部向けの ALB に HTTPS で送る。ALB の SG に、この Lambda の SG からの 443 を足す。トークンは Secrets Manager から読む（Secrets Manager の VPC エンドポイントか NAT を通す。作る issue で決める）。
- ffmpeg は LGPL か GPL のバイナリで、リポジトリには入れず、コンテナイメージのビルドのときに取ってくる。コマンドとして使うだけなので、`THIRD_PARTY_NOTICES.md` に使っていることを書く。PDF には AGPL の PyMuPDF は使わず、pypdfium2（Apache-2.0 か BSD-3-Clause）を使う。

### 6.5 失敗の通知

- EventBridge のルールで、ステートマシンの実行の状態が `FAILED`、`TIMED_OUT`、`ABORTED` になったものを、SNS のトピック `rc-alerts-<env>` に送る。
- SNS から Amazon Q Developer in chat applications で Slack のチャンネルに送る。Slack のワークスペースとチャンネルをつなぐ操作は、最初の1回だけ人がコンソールで行い、チャンネルの ID を Terraform の変数で渡す。この SNS のトピックは、Step 7 の CloudWatch のアラームでも使う。

### 6.6 夜間と休日

- 止めている間（3:00〜12:00）は API がないので、メッセージを送れず、新しい処理は始まらない。
- 3:00 の直前に始まった処理は、結果を知らせる Lambda が API に届かず、再試行の後に失敗する。添付は `processing` のまま残る。メッセージの一覧の API は、`processing` のまま1時間を過ぎた添付を `failed` として返す。この場合も Slack に通知が来る。

### 6.7 処理にかかる時間

ほかの人の画面にサムネイルが出るまでの時間は、主に GuardDuty の検査を待つ時間と、Lambda のコールドスタート（しばらく使われていなかったときの初めの1回）で決まる。どちらも AWS の資料に目安がないので、stg で画像、動画、PDF ごとに測り、遅ければ検査の結果を待つ間隔（5秒）などを見直す。Lambda のコールドスタートをなくす設定（プロビジョニングされた同時実行）は、常に料金がかかるので使わない。

## 7. 画面

- チャットの送信欄に、添付のボタンを足す。選んだファイルは、3 の決まりを画面でも確かめ、送信欄に並べる。
- 送信のボタンを押すと、メッセージの送信の API を呼び、すぐに一覧にメッセージを出す。そのあと添付ごとに S3 へ並列にアップロードし、進み具合を出す。送った本人の画面では、アップロードの間とサーバーの処理の間、手元のファイルからプレビュー（画像はそのもの、動画と PDF は種類の印）を出す。
- アップロードが終わったら（失敗したものも含めて）、完了の API を呼ぶ。
- メッセージの添付は、サムネイルを並べて出す。押すと元のファイルを保存する。動画と PDF は、サムネイルに種類の印を付ける。
- `uploading` は送った本人以外には「送信中」、`processing` は「処理中」、`infected`、`failed`、`expired` は 3 と 4 の文で出す。
- `message.updated` を受けたら、一覧のそのメッセージを置き換える。

## 8. ローカルとテスト

- ローカルの S3 は使わず、添付は `CHANNEL_LAYER_URL` と同じく、設定（`ATTACHMENTS_BUCKET`）がなければ使えない形にする。画面は添付のボタンを出さない。
- バックエンドの自動テストは、S3 と Step Functions の呼び出しを botocore の Stubber で置き換える。
- Lambda は、自分で作った画像、動画、PDF（と、わざと壊したファイル）で、関数ごとにテストする。テストのデータはテストの中で作り、リポジトリに置くなら自分で作ったものだけにする。
- 本物の AWS での流れ（検査、Step Functions、Slack の通知）は、stg で確かめる。

## 9. 料金の見込み

| 項目 | 見込み |
|---|---|
| S3 | 数 GB までなので月 1 USD 未満 |
| GuardDuty の S3 のマルウェア検査 | 12か月は無料の範囲（月 1,000 件、1 GB）。その後もこの使い方なら月 1 USD 未満 |
| Step Functions | 無料の範囲（月 4,000 回の遷移） |
| Lambda | 無料の範囲 |
| ECR（Lambda のイメージ4つ） | 動画のイメージが大きく、合わせて 1 GB 前後で月 0.1 USD 前後 |
| Secrets Manager | 1つで月 0.4 USD |
| SNS と Amazon Q Developer | 無料の範囲 |

## 10. 作業の分け方

1つの PR で終わる大きさに分けた案です。issue にするときは `/tasks-to-issues` を使います。stg で動いたのを確かめてから、prd に広げます。

| # | 作業 | 依存 |
|---|---|---|
| 1 | `Attachment` のモデル、メッセージの送信の `attachments` と署名付き POST、アップロードの完了の API、一覧の `attachments`（署名付き GET、`expired`、`uploading` のまま1時間を過ぎた添付）、S3 と Step Functions の呼び出し（設定がなければ使わない） | なし |
| 2 | 内部の結果の API、`message.updated` の配信、`processing` のまま1時間を過ぎた添付の扱い | 1 |
| 3 | 画面：添付の選択、送信の後のアップロードと進み具合、本人のプレビュー、サムネイルと状態の表示 | 1、2 |
| 4 | Lambda の足場（`lambda/`、CI の lint とテスト、イメージのビルドと ECR への登録）と、画像、動画、PDF のサムネイルの関数 | なし |
| 5 | stg の S3 のバケット、CORS、90日のライフサイクル、GuardDuty の S3 のマルウェア検査 | なし |
| 6 | stg の Step Functions、Lambda の関数、結果を知らせる Lambda、Secrets Manager、ALB の SG、WAF の `/api/internal/` のルール、ECS のタスクロールの権限 | 4、5 |
| 7 | stg の失敗の通知（EventBridge、SNS、Amazon Q Developer、Slack）。Slack をつなぐ手順を人に書く | 6 |
| 8 | stg での確認（画像、動画、PDF の同時の添付、壊れたファイルでの Slack の通知、処理にかかる時間）と、prd への展開 | 3、6、7 |
