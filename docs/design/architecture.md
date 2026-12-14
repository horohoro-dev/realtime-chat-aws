# 構成の全体像

作成日：2026-11-25
更新日：2026-12-14

この文書は、AWS 構成の全体像と、主な論点に対する方針をまとめたものです。決めた方針は [ADR](../adr/README.md) に理由を残します。「方針（未決定）」と書いた項目は、まだ ADR がない現時点の案です。料金に関する記述は確かめていない見込みで、作る段階で AWS の料金ページで確かめます。

## 1. 要点

- アプリは ECS on Fargate で動かし、プライベートサブネットに置きます。外への通信は NAT インスタンスが中継します。
- チャットのリアルタイム通信は WebSocket で行います。ALB が WebSocket をそのまま ECS に通し、複数のタスクの間のメッセージの配信は ElastiCache（Valkey）の Pub/Sub で行います（[ADR-0001](../adr/0001-realtime-websocket-elasticache.md)）。
- 添付ファイルは、ブラウザから S3 に直接アップロードします。アップロードの完了と GuardDuty の検査の結果がそろったら、API が添付ごとに Step Functions の実行を始め、ファイルの種類ごとに Lambda で表示用のファイルとサムネイルを作ります（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。
- API Gateway は使いません。Lambda は、Step Functions の中の処理と、GuardDuty の検査の結果を API に知らせることにだけ使います。

## 2. 構成図（目標の形）

```
ブラウザ
  |  HTTPS / WebSocket
  v
Route 53 → CloudFront ＋ WAF
             |                    |
             | 画面の配信          | /api/* と /ws/*
             v                    v
   S3（フロントエンド）       ALB（内部向け、プライベートサブネット、2つの AZ）
                                  |
                                  v
                    ECS on Fargate（Django。プライベートサブネット、2つの AZ）
                      |            |              |
                      v            v              v
              RDS PostgreSQL   ElastiCache    S3（添付ファイル）
              （メッセージの保存）（Pub/Sub）      |
                                                  | アップロードしたファイル
                                                  v
                                   GuardDuty のマルウェア検査（S3）
                                                  |
                                                  | 検査の結果のイベント
                                                  v
                                   EventBridge → 検査の結果の Lambda → API が記録
                                                  |
                                   アップロードの完了と検査の結果がそろったら、
                                   API が添付ごとに Step Functions の実行を始める
                                                  |
                                    検査の結果と種類で分岐（Choice）
                                    /             |            \
                              画像の Lambda   動画の Lambda   PDF の Lambda
                              （表示用と       （圧縮と        （サムネイル。元の
                               サムネイル）     サムネイル）     PDF を写す）
                                    \             |            /
                           元のファイルを消す → 結果を API に通知 → WebSocket で画面に反映

失敗したとき：Step Functions の失敗 → EventBridge → SNS → Slack
監視：CloudWatch のアラーム → SNS → Slack
```

## 3. 論点ごとの方針

### 3.1 チャットの同期

方針（決定）：WebSocket を使い、ECS の Django（Django Channels）で受けます。複数のタスクの間の配信には ElastiCache を使います。理由とほかの案との比較は [ADR-0001](../adr/0001-realtime-websocket-elasticache.md) にあります。

Step 1 ではメッセージを数秒ごとに取りに行く方式（ポーリング）で作り、[作業計画](../roadmap.md)の Step 5 で WebSocket に置き換えました。

方針（決定）：Step 5 の作り方は [ADR-0007](../adr/0007-websocket-elasticache-serverless.md) にあります。

- バックエンドは gunicorn と uvicorn のワーカーで、ASGI で動かします。
- WebSocket のパスは `/ws/rooms/<room_id>/` です。CloudFront の `/ws/*` の経路で、API と同じ ALB に送ります。
- 画面は 30 秒ごとに ping を送ります。切れたらつなぎ直し、メッセージの一覧を取り直します。
- 配信には ElastiCache Serverless（Valkey）を stg と prd に1つずつ置きます。Serverless は複数の AZ に分けて置かれ、データを保存しません。

方針（決定）：WebSocket で送る JSON と、配信の設定は次のとおりです。

- 画面からは `{"type": "ping"}` だけを受け、`{"type": "pong"}` を返します。ほかに受けたものは無視します。メッセージの書き込みは HTTP の API で行います。
- メッセージの送信の API（`POST /api/rooms/<room_id>/messages/`）は、保存がコミットされた後に、同じルームの接続へ次の形で配ります。`message` は、メッセージの一覧の API が返す1件と同じ JSON です。

  ```json
  {"type": "message", "message": {"id": 1, "sender": {"id": 2, "username": "alice"}, "body": "こんにちは", "created_at": "2026-12-06T12:00:00+09:00"}}
  ```

- 配信に失敗しても、メッセージは保存済みなので、送信の API は 201 を返し、失敗をログに残します。画面はつなぎ直したときに一覧を取り直します。
- 接続先の Valkey は、ECS のタスクに環境変数 `CHANNEL_LAYER_URL` で渡します。stg と prd では TLS（`rediss://`）だけを受け付けます。
- `CHANNEL_LAYER_URL` がないか空のときは、channel layer を使いません。WebSocket の接続を拒み、メッセージの配信を省きます。HTTP の API はそのまま動きます。
- channel layer は channels_redis の Pub/Sub の channel layer（`RedisPubSubChannelLayer`）を使います。標準の `RedisChannelLayer` は、クラスターモード（Serverless）でグループへの配信が CROSSSLOT で拒まれました。試した結果は ADR-0007 にあります。設定は `backend/config/settings/base.py` の1か所です。
- Pub/Sub の配信はキーに残らず、その時点で購読しているタスクにだけ届きます。届かなかったメッセージは、画面がつなぎ直して一覧を取り直すときに埋まります。
- ローカルと E2E は docker compose（CI ではサービスコンテナ）の Valkey、バックエンドの自動テストはメモリの channel layer を使います。Pub/Sub は DB の番号で分かれないので、E2E は channel layer の `prefix` を `e2e` にして、同じ Valkey を使う開発の Django と配信を分けます。
- ElastiCache は `infra/modules/aws/elasticache` で作り、stg と prd に置きます。
- 使用量に上限を付けて、料金が増え続けないようにします。stg と prd は、どちらもデータ 1 GB、処理 5000 ECPU/秒です（`infra/<env>/variables.tf` の `elasticache`）。channel layer はデータを残さないので、スナップショットは取りません。
- 接続したときと切れたときに、利用者の id とルームの id をログ（INFO）に出します。

### 3.2 メッセージの保存と配信

方針（決定）：メッセージの保存は RDS（PostgreSQL）、配信は ElastiCache と役割を分けます（[ADR-0001](../adr/0001-realtime-websocket-elasticache.md)）。

### 3.3 添付ファイルの処理

方針（決定）：Step Functions の標準のワークフローを使い、添付ごとに1回実行します（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。実行を始めるのは API で、アップロードの完了と GuardDuty の検査の結果がそろった時点で始めます。1つのメッセージの複数の添付は、添付ごとの実行が並んで動きます。詳しい流れは [Step 6 の添付ファイルの設計](step6-attachments.md)の 2 と 6.3 にあります。理由は次のとおりです。

- 検査の結果とファイルの種類による分岐（Choice）、失敗時の再試行（Retry）、失敗の扱い（Catch）を、コードではなく定義として書けます。
- 処理の流れが AWS のコンソールで図として見えます。どこで失敗したかを説明しやすくなります。
- ECS のタスクを処理に使わないので、チャットの応答と重い処理（動画）が互いに影響しません。

ほかの案は次の2つです。

- ECS だけで処理する。Celery などのジョブの仕組みと、ワーカーのタスクとキューが要ります。
- S3 のイベントから Lambda を直接呼ぶ。分岐、並列、失敗の扱いを Lambda の中に自分で書くことになります。

### 3.4 Lambda と API Gateway

方針（決定）：

- Lambda は、Step Functions の中のサムネイル作りと、表示用の画像と動画の作成、結果を API に知らせる処理に使います。どれもコンテナイメージの Lambda にします。動画の圧縮は ffmpeg が要り、1回の上限は Lambda の上限の15分です。添付できる動画の大きさは 100 MB までにします。
- GuardDuty の検査の結果のイベント（EventBridge）を受けて API に知らせる処理にも、Lambda を使います（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。
- API Gateway は使いません。API は ALB と ECS で受けます。入口を2つにすると、認証と WAF の設定が2か所に分かれるためです。

### 3.5 ネットワーク

方針（決定）：ECS のタスクと RDS と ElastiCache はプライベートサブネットに置きます。外への通信は、パブリックサブネットの NAT インスタンスが中継します。NAT ゲートウェイより料金を抑えるためです。prd は AZ ごとに NAT インスタンスを1台置きます。

方針（決定）：ElastiCache は、1a と 1c のプライベートサブネットに置きます。SG（`rc-elasticache-<env>`）で、API のタスクの SG からの 6379 番だけを受けます。API のタスクの SG も、ElastiCache の SG への 6379 番だけを送信で許します。マイグレーションのタスクは ElastiCache を使わないので、許しません。通信は TLS（`rediss://`）で、Serverless では TLS が必須です。

### 3.6 マルチ AZ とバックアップ

方針（決定）：prd の RDS は、マルチ AZ 配置（インスタンス、待機は1台）を常に有効にします。stg はシングル AZ です。マルチ AZ DB クラスターを選ばなかった理由は [ADR-0004](../adr/0004-prd-rds-multi-az-instance.md) にあります。Step 8 で、AWS FIS かフェイルオーバーを伴う再起動で切り替えを起こし、切り替わるまでの時間とアプリへの影響を測ります。

方針（決定）：prd の RDS は、AWS Backup で毎日バックアップを取り、35 日残します。stg は取りません。

- 時刻は日本時間の 19:00 に始め、21:00 までに終えます。RDS は止まっている時間（3:00〜11:30）にバックアップできないためです。RDS 自身の自動バックアップ（22:00〜22:30）と重なると、AWS Backup は自動バックアップの写しを取り、バックアップの系統が分かれるので、重ねません。
- RDS 自身の自動バックアップ（7 日）も残し、7 日以内の時点への復元に使います。
- ボールトは、ガバナンスモードでロックし、残す日数を 7〜35 日に限ります。計画を誤って短くしても、ジョブが失敗して気づけます。権限があればロックを外せるので、環境を片づけるときにボールトを消せます。コンプライアンスモードは、猶予の期間を過ぎると AWS も含めて誰もロックを外せず、復旧ポイントが残るあいだボールトを消せないので、使いません。
- 料金：AWS Backup で取った RDS のスナップショットは、RDS のバックアップの保存として請求されます。東京リージョンでは、DB のストレージ（prd は 20 GB）と同じ量までは自動バックアップと合わせて無料で、超えた分が 1 GB 月あたり 0.095 USD です（AWS の料金の一覧で 2026-12-06 に確かめた）。スナップショットは2つ目から増分なので、今のデータの量では無料の範囲に収まる見込みです。AWS Backup の料金の一覧には、RDS を普通のボールトに置く料金と、RDS の復元の料金の項目はありません。ボールトのロックは無料です。
- 復元の手順と試した結果は、[RDS の復元の Runbook](../operations/rds-restore.md) にあります。

方針（決定）：添付ファイルの S3 のバケット（`rc-attachments-<env>`）は、バックアップを取らず、バージョニングもしません（[Step 6 の設計](step6-attachments.md)の 6.1）。

- オブジェクトは作ってから90日で消える一時的なデータで、添付を消す機能も、上書きもありません（キーは毎回新しい UUID）。
- 誤って消しうるのは Terraform の操作だけなので、バケットに `prevent_destroy` を付けて防ぎます。

方針（決定）：

- ECS のタスクと NAT インスタンスは、prd では2つの AZ（1a と 1c）に置きます。stg は 1a に1つずつです。

### 3.7 認証

方針（決定）：stg と prd のログインは、Cognito のマネージドログイン（`auth.<環境のドメイン>`）で行い、Django が OIDC の認可コードのフローで結果を受け取って、Django のセッションを作ります。ルームのメンバーかどうかの判定は、Django が DB を見て行います。

方針（決定）：WebSocket の接続も、同じドメインのセッションの Cookie で認証します（[ADR-0007](../adr/0007-websocket-elasticache-serverless.md)）。次の接続は拒みます。

- Origin が画面のオリジン（環境変数 `APP_ORIGIN`）でない接続と、Origin のない接続。Django Channels の `OriginValidator` を使い、許す Origin を設定 `WEBSOCKET_ALLOWED_ORIGINS` の1か所で決めます。ワイルドカードは使いません。
  - `ALLOWED_HOSTS` は ALB のホストです。CloudFront から ALB に送るときに Host が ALB の名前に変わるためです。画面のオリジンとは一致しないので、`ALLOWED_HOSTS` で Origin を検査する `AllowedHostsOriginValidator` は使いません。
  - ローカルは Vite の開発サーバー（`http://localhost:5173`）、`vite preview`（`http://localhost:4173`）、Django（`http://localhost:8000`、`http://127.0.0.1:8000`）を許します。
- ログインしていない接続と、利用者名を決めていない利用者の接続。HTTP の API と同じ条件です。
- ないルームと、ルームのメンバーでない接続。

つないだ後は、次のときに接続を閉じます（`backend/apps/rooms/consumers.py`、`backend/apps/rooms/signals.py`）。

- ログアウトしたとき：その利用者のすべての接続を閉じます。
- ルームのメンバーから外されたとき：その利用者の、そのルームの接続を閉じます。
- 接続から `WEBSOCKET_MAX_AGE_SECONDS`（1時間）たったとき。画面はつなぎ直し、そのときにセッションと所属を確かめ直します。セッションの期限切れは、これで反映します。

ログインの流れ：

1. 画面のログインのボタンは、どの環境でも Django の入口 `/api/login/?next=<元の画面の URL>` に飛ばします。
   - stg と prd では、Django が state と nonce をセッションに置き、Cognito の `/oauth2/authorize` に飛ばします。
   - ローカルとテストでは、仮のログイン `/api/auth/login/` に飛ばします。画面は環境を知らなくて済みます。
2. Cognito は、ログインと登録の画面を出します。HTML は作らず、Terraform で Cognito が用意する既定の見た目のスタイルを付けます。
3. Cognito は、認可コードを付けて `/api/login/callback/` に戻します。Django は次のことをします。
   - state を確かめる
   - クライアントシークレットを使って、コードをトークンに換える
   - ID トークンの署名、発行者、クライアントの ID、期限、nonce を確かめる
   - `sub` で利用者を探し、いなければ作る
   - セッションを作り、元の画面に戻す
   - ライブラリは Authlib（BSD-3-Clause）を使います。
4. OIDC のコールバックとログアウトの戻り先の URL は、Cognito のアプリのクライアントに登録したもの（`https://<環境のドメイン>/api/login/callback/` と `https://<環境のドメイン>/`）だけです。CloudFront から ALB に送るときに Host が ALB の名前に変わるので、Django はこれらの URL を、環境変数 `APP_ORIGIN` から組み立てます。

利用者名の決め方：

- Cognito から受け取るのは `sub` とメールアドレスで、利用者名はありません。メールアドレスを利用者名にすると、同じルームの人にメールアドレスが見えます。
- 初めてログインした利用者は、利用者名が決まっていない状態で作ります。`username` には重複しない仮の値（`sub`）を入れ、`username_chosen` を False にします。
- `GET /api/me/` は、利用者名が決まっていないとき `username` を null で返します。画面は、ルームの画面の代わりに利用者名を決める画面を出し、`POST /api/me/username/` で決めます。決めた後は変えられません。
- 利用者名が決まっていない利用者は、メンバーの追加で探せません。ルームとメッセージの API も使えず、403 になります。決める前の `username` は `sub` なので、ほかの利用者に見せません。
- 同じ利用者が利用者名を同時に送ったときは、利用者の行をロックしてから決まっているかを確かめるので、1つだけが通り、後のものは 409 になります。

ログアウトの流れ：

- 画面のログアウトのボタンは `POST /api/logout/`（CSRF のトークンが要る）を呼びます。Django はセッションを終え、次に画面が移る URL を返します。
- stg と prd では、Cognito の `/logout` の URL を返します。Cognito は自分のセッションも終えて、画面のトップに戻します。画面は、応答の前にログアウトのボタンが消えても、この URL に移ります。
- Django のセッションを終えた後、Cognito の `/logout` に移る前に止まると（通信が切れたなど）、Cognito のセッションが残ります。Cognito のセッションは最後にサインインしてから1時間で切れるので、その間にログインのボタンを押すと、パスワードを聞かれずにログインします。ログインのたびにサインインさせる（`prompt=login`）と手間が大きいので、この残り方は受け入れます。
- ローカルとテストでは、画面のトップを返します。

方針（決定）：開発用の仮のログイン（`/api/auth/`）と Django の管理画面（`/admin/`）は、stg と prd の URL に含めません。ローカルとテストでだけ使います。

- どちらもユーザー名とパスワードで入る画面で、パスワードの試行回数の制限がありません。公開すると、総当たりを試されます。
- stg と prd のログインは Cognito で行い、試行回数の制限も Cognito が持つので、仮のログインは要りません。
- AWS 上のデータを見たり直したりするときは、ECS Exec でタスクの中の `python manage.py shell` を使います。

### 3.8 WAF と Shield

方針（決定）：WAF の Web ACL を、stg と prd の CloudFront に付けます（`infra/modules/aws/wafv2`）。CloudFront 用なので us-east-1 に作ります。ALB は内部向けにし、CloudFront の VPC オリジンからだけ受けるので、WAF を通らずに ALB に届く道はありません（[ADR-0005](../adr/0005-alb-cloudfront-vpc-origin.md)）。

| 優先順 | ルール | 中身 |
|---|---|---|
| 0 | `ip-reputation` | AWS のマネージドルール `AWSManagedRulesAmazonIpReputationList`。攻撃や bot に使われている IP を止める |
| 1 | `rate-limit` | 1つの IP から5分に2000件を超えたら、下回るまで止める。値は、画面が3秒ごとにメッセージを取り直していたとき（Step 1〜4）の見積もり（1つの画面で5分に約100件）から決めたもの。見直しは保留している（[作業計画](../roadmap.md)の4章） |
| 2 | `common` | `AWSManagedRulesCommonRuleSet`。OWASP の上位の攻撃（XSS、大きすぎる本文など） |
| 3 | `known-bad-inputs` | `AWSManagedRulesKnownBadInputsRuleSet`。Log4j などの既知の悪い入力 |
| 4 | `sqli` | `AWSManagedRulesSQLiRuleSet`。SQL インジェクション。誤検知を確かめるまで、止めずに数えるだけにする |

ルールの選び方、比べたほかのマネージドルール、WAF の料金と付ける場所の理由は、[ADR-0006](../adr/0006-waf-cloudfront-managed-rules.md) にあります。

- どのルールにも当たらないリクエストは通します。
- 誤検知が出たルールは、マネージドルールの中のそのルールだけを、止めずに数える（`rule_action_overrides` で Count にする）形で除外します。除外した理由は、モジュールのコードのコメントに書きます。
- ログは us-east-1 の CloudWatch Logs（`aws-waf-logs-rc-<env>`）に送り、30日残します。誤検知を調べるために、止めたリクエストと数えたリクエストだけを残します。Cookie（セッションと CSRF のトークン）と `X-CSRFToken` ヘッダーの値は、ログとリクエストのサンプルの両方で置き換えます（データ保護）。
- Web ACL を付けるのは、環境ごとに CloudFront のディストリビューション1つだけです。ALB と Cognito のユーザープールには付けません。
- API の応答をキャッシュしないことは、WAF とは別に CloudFront の設定で守っています（`/api/*` は `Managed-CachingDisabled`）。
- Shield Standard は追加の料金なしで自動的に有効です。Shield Advanced は月額の料金が高いため使いません。
- WAF の検知を Slack に通知することは、Step 7 で決めます。

### 3.9 監視と通知

方針（未決定）：

- CloudWatch のアラーム → SNS → Amazon Q Developer in chat applications（旧 AWS Chatbot。AWS の通知を Slack に送るサービス）→ Slack の流れにします。
- 開発者に通知するもの：アラーム、Step Functions の失敗、GuardDuty の検知、デプロイの成功と失敗
- CloudWatch のダッシュボードで、WebSocket の接続数、メッセージの遅延、添付ファイルの処理時間を見ます。

### 3.10 IaC と環境

方針（決定）：AWS Organizations で、次の5つのアカウントに分けます。

| アカウント | 役割 |
|---|---|
| management | 組織の管理、SCP（組織のアカウントに一律にかける権限の制限）、IAM Identity Center（人がログインする入口） |
| security | GuardDuty、Security Hub などの検知の結果を集めて見る |
| log-archive | CloudTrail とアプリのログの写しを、消せない形で保存する |
| stg | 検証用の環境 |
| prd | 本番用の環境 |

分ける理由は次のとおりです。

- stg の操作の誤りや権限の漏れが、prd に及ばないようにします。
- ログを別のアカウントに置くことで、stg や prd の権限を持つ人でも監査の記録を消せないようにします。

security と log-archive のアカウントは、組織のアカウントの数の上限のため、まだ作れていません（[作業計画](../roadmap.md)の4章、#167）。

方針（決定）：Terraform は、共通のモジュール（infra/modules/aws）と環境ごとのルート（infra/stg、infra/prd）に分けます。

方針（決定）：独自ドメインには、Route 53 で登録したドメインを使います。Cognito のカスタムドメインと、ACM の証明書を使った HTTPS を見せるためです。CloudFront の既定のドメインでは、どちらも使えません。ドメイン名は DNS や証明書の公開ログで誰でも見られるため、秘密として扱わず、環境ごとのルートの locals に書きます。

ホストゾーンは、prd に親のドメインのゾーンを、stg に `stg.` のサブドメインのゾーンを Terraform で作ります。登録したドメインのネームサーバーは prd のゾーンの NS に向けます。stg のサブドメインは、prd のゾーンに置いた NS レコードで stg のゾーンに委任します。この NS レコードの値は stg の output `name_servers_realtime_chat` なので、stg のゾーンを作り直したときは prd の値も書き換えます。ドメインのネームサーバーの設定は Terraform で管理せず、Route 53 の「登録済みドメイン」の画面で人が変えます。

### 3.11 CI/CD

方針（決定）：GitHub Actions を使います（`.github/workflows/`）。

- lint、型検査、テスト、ビルドを並列のジョブで動かす。変更のあった側のジョブだけを動かす
- Trivy（依存の脆弱性、秘密の値、Dockerfile と Terraform の設定の検査）。terraform fmt と tflint は CI では動かさず、手元の `make lint`（`lint-infra`）で動かす
- Trivy の結果を Actions の Artifact に残す
- ワークフローを変えた PR で、pinact でアクションが SHA で固定され、版のコメントがその SHA と合っているかを確かめる
- コンテナイメージと Lambda のビルド、ECR への登録、stg への自動デプロイ、prd への承認付きのデプロイ

方針（決定）：Terraform の state は環境ごとのアカウントの S3 に置き、plan と apply は手元から動かします。GitHub Actions では Terraform を動かしません。PR を作る人が手元で plan を確かめ、stg は develop へ、prd は main へのマージの後に apply します。仕組みは [Terraform の CI/CD](cicd/terraform.md) に、この形を選んだ理由は [ADR-0010](../adr/0010-terraform-local-s3-backend.md) にあります。

方針（決定）：アプリは、develop への push で stg に自動でデプロイし、main への push で prd に承認付きでデプロイします。prd のデプロイは、GitHub の Environment `prd` の承認の後に動き、stg で DB への接続を確かめたイメージを、同じダイジェストのまま prd の ECR に写して使います。main からイメージを作り直しません。詳しくは [アプリのデプロイ](cicd/app-deploy.md) の「8. prd へのデプロイ」にあります。

### 3.12 SLO と障害の試験

方針（未決定）：

- SLO（Service Level Objective。サービスの品質の目標値）の例：「メッセージの送信 API の成功率 99.5%（30日間）」「メッセージが相手の画面に届くまで 2秒以内の割合が 99%」。数値は作る段階で決めます。
- AWS FIS（Fault Injection Service。AWS が用意する、わざと障害を起こすサービス）で、ECS のタスクの停止や AZ の障害を再現します。
- 結果をポストモーテム（障害の振り返りの記録）と Runbook（対応の手順書）に残します。

## 4. 費用

方針（決定）：月額の上限は細かく決めません。かわりに、使わない時間のリソースを止めて料金を抑えます。

- 夜間と休日は、EventBridge Scheduler（決めた時刻に AWS の操作を実行するサービス）で、ECS のタスク数を 0 にし、RDS と NAT インスタンスを止めます。
- 止めている間は、CloudFront がメンテナンスのページを返します。
- RDS は止めてから7日たつと自動で起動します。毎日起動するので、この上限にはかかりません。
- ElastiCache は Serverless にし、時間外も動かしたままにします。止める機能がなく、消して作り直す仕組みを作っても安くなるのは月 約 5.6 USD だけだからです（[ADR-0007](../adr/0007-websocket-elasticache-serverless.md)）。データは最小の 100 MB で数えるので、stg は月 約 7.4 USD と処理の料金です。夜間と休日のスケジュール（4.1）の対象に入れません。
- 止めている間に WebSocket（`/ws/*`）につなごうとすると、ALB が 503 を返し、CloudFront がメンテナンスのページを返します。画面は接続に失敗したものとして、つなぎ直しを続けます。

### 4.1 動かす時間帯と止め方

方針（決定）：stg と prd は、決めた時間帯だけ動かします。土日と祝日も同じです。

- stg と prd：日本時間の毎日 12:00〜翌 3:00。開発している間は、prd も stg と同じ時間帯に触るので、そろえます。公開するときに prd の時間帯を見直します

stg：

| 時刻（Asia/Tokyo） | 曜日 | 操作 |
|---|---|---|
| 3:00 | 毎日 | API のサービスのタスク数を 0 にし、RDS と NAT インスタンスを止める |
| 11:30 | 毎日 | RDS と NAT インスタンスを起動する |
| 12:00 | 毎日 | API のサービスのタスク数を 1 に戻す |

prd：

| 時刻（Asia/Tokyo） | 曜日 | 操作 |
|---|---|---|
| 3:00 | 毎日 | API のサービスのタスク数を 0 にし、RDS と NAT インスタンス（1a と 1c）を止める |
| 11:30 | 毎日 | RDS と NAT インスタンスを起動する |
| 12:00 | 毎日 | API のサービスのタスク数を 2 に戻す（1a と 1c に1つずつ） |

- 時間外に手で起動しても、次の止める時刻（3:00）に止まります。終日動かしたいときは、スケジュールを無効にします。
- RDS は止まっている間はバックアップをせず、バックアップ中は止められません。RDS のバックアップとメンテナンスは、動いている時間帯に置きます。stg はバックアップが 1:00〜1:30、メンテナンスが月曜 2:00〜2:30、prd はバックアップが 22:00〜22:30、メンテナンスが月曜 23:00〜23:30 です。
- prd の RDS はマルチ AZ 配置でも止められます。起動した後に、主と待機の AZ が入れ替わることがあります。
- RDS の起動には数分から10分ほどかかります。API のタスクは、NAT を通ってイメージとシークレットを取り、RDS に接続するので、30分空けてから起動します。
- スケジュールは `infra/modules/aws/eventbridge_scheduler` にあり、AWS の API を直接呼ぶユニバーサルターゲット（`ecs:updateService`、`rds:stopDBInstance` など）を使います。時刻は `infra/<環境>/variables.tf` の `scheduler` で変えます。
- スケジュールの実行ロール（`rc-scheduler-<環境>`）が許すのは、その環境の API のサービスのタスク数の変更と、その環境の RDS と NAT インスタンスの停止と起動だけです。
- ECS のサービスは ecspresso が作り、Terraform では扱いません。RDS と EC2 は、止まっているか動いているかを Terraform の設定に持ちません。このため、Terraform の plan は、スケジュールが変えたタスク数や止めたインスタンスを戻そうとしません。
- 時間外に使うときと、早めに止めるときは、手元から `make aws-up ENV=<環境>` と `make aws-down ENV=<環境>` で起動と停止をします（`scripts/aws_cost_cutter/README.md`）。

メンテナンスのページ：

- `frontend/maintenance.html` を、画面のデプロイで S3 のバケットの直下に置きます。
- ページに出す時間帯は、ビルドのときに環境変数 `VITE_SERVICE_HOURS` で入れます。値はデプロイのワークフロー（deploy-stg など）が環境ごとに渡すので、ほかの環境の URL や時間帯はページに入りません。渡さないビルドでは、時刻の代わりに「決めた時間帯」と出します。
- API のタスクが 0 のとき、ALB は 503 を返します。CloudFront は、オリジンが 502、503、504 を返したとき、このページを 503 で返します（カスタムエラーレスポンス）。エラーの応答は10秒だけキャッシュするので、起動した後すぐに戻ります。
- 画面（`index.html` と assets）は S3 から返るので、止めている間も開けます。画面の API のクライアントは、502、503、504 で HTML が返ったら、メンテナンスのページへ移ります。

止めている間の制約：

- 止めている間に `backend/` を変える PR を develop にマージすると、deploy-stg は RDS が止まっているのを見て、ECS を変えずに失敗で終えます（`docs/design/cicd/app-deploy.md` の手順0）。画面のジョブも動きません。起動してから deploy-stg を develop で Run workflow して動かし直します。

マルチ AZ やバックアップなど、可用性を示すための構成は、料金を理由に省きません。
