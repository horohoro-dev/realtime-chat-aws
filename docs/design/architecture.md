# 構成の全体像

作成日：2026-11-25
更新日：2026-12-15

この文書はAWS構成の全体像と、主な論点に対する方針をまとめたものです。決めた方針は[ADR](../adr/README.md)に理由を残します。「方針（未決定）」と書いた項目は、まだADRがない現時点の案です。料金に関する記述は確かめていない見込みで、作る段階でAWSの料金ページで確かめます。

## 1. 要点

- アプリはECS on Fargateで動かし、プライベートサブネットに置きます。外への通信はNATインスタンスが中継します。
- チャットのリアルタイム通信はWebSocketで行います。ALBがWebSocketをそのままECSに通し、複数のタスクの間のメッセージの配信はElastiCache（Valkey）のPub/Subで行います（[ADR-0001](../adr/0001-realtime-websocket-elasticache.md)）。
- 添付ファイルはブラウザからS3に直接アップロードします。アップロードの完了とGuardDutyの検査の結果がそろったら、APIが添付ごとにStep Functionsの実行を始め、ファイルの種類ごとにLambdaで表示用のファイルとサムネイルを作ります（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。
- プロフィール画像も、ブラウザから添付と同じS3のバケットに直接アップロードし、GuardDutyで検査します。検査を通ったら、APIがLambdaを同期で呼んで画像を作ります（[プロフィールの設計](profile.md)の3、[ADR-0012](../adr/0012-avatar-without-step-functions.md)）。
- API Gatewayは使いません。LambdaはStep Functionsの中の処理、GuardDutyの検査の結果をAPIに知らせること、APIが呼ぶプロフィール画像の作成にだけ使います。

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

プロフィール画像：S3（avatar-uploads/）→ GuardDuty → EventBridge → 検査の結果の Lambda → API が記録
                  → 検査を通ったら、API がプロフィール画像の Lambda を同期で呼ぶ → S3（avatars/）
                  → API が署名付き GET の URL で配る

失敗したとき：Step Functions の失敗 → EventBridge → SNS → Slack
監視：CloudWatch のアラーム → SNS → Slack
```

## 3. 論点ごとの方針

### 3.1 チャットの同期

方針（決定）：WebSocketを使い、ECSのDjango（Django Channels）で受けます。複数のタスクの間の配信にはElastiCacheを使います。理由とほかの案との比較は[ADR-0001](../adr/0001-realtime-websocket-elasticache.md)にあります。

Step 1ではメッセージを数秒ごとに取りに行く方式（ポーリング）で作り、[作業計画](../roadmap.md)のStep 5でWebSocketに置き換えました。

方針（決定）：Step 5の作り方は[ADR-0007](../adr/0007-websocket-elasticache-serverless.md)にあります。

- バックエンドはgunicornとuvicornのワーカーで、ASGIで動かします。
- WebSocketのパスは`/ws/rooms/<room_id>/`です。CloudFrontの`/ws/*`の経路で、APIと同じALBに送ります。
- 画面は30秒ごとにpingを送ります。切れたらつなぎ直し、メッセージの一覧を取り直します。
- 配信にはElastiCache Serverless（Valkey）をstgとprdに1つずつ置きます。Serverlessは複数のAZに分けて置かれ、データを保存しません。

方針（決定）：WebSocketで送るJSONと、配信の設定は次のとおりです。

- 画面からは`{"type": "ping"}`だけを受け、`{"type": "pong"}`を返します。ほかに受けたものは無視します。メッセージの書き込みはHTTPのAPIで行います。
- メッセージの送信のAPI（`POST /api/rooms/<room_id>/messages/`）は、保存がコミットされた後に同じルームの接続へ次の形で配ります。`message`はメッセージの一覧のAPIが返す1件と同じJSONです。

  ```json
  {"type": "message", "message": {"id": 1, "sender": {"id": 2, "public_id": "k3x9p2mq", "display_name": "alice"}, "body": "こんにちは", "created_at": "2026-12-06T12:00:00+09:00"}}
  ```

- 配信に失敗してもメッセージは保存済みなので、送信のAPIは201を返し、失敗をログに残します。画面はつなぎ直したときに一覧を取り直します。
- 接続先のValkeyはECSのタスクに環境変数`CHANNEL_LAYER_URL`で渡します。stgとprdではTLS（`rediss://`）だけを受け付けます。
- `CHANNEL_LAYER_URL`がないか空のときは、channel layerを使いません。WebSocketの接続を拒み、メッセージの配信を省きます。HTTPのAPIはそのまま動きます。
- channel layerはchannels_redisのPub/Subのchannel layer（`RedisPubSubChannelLayer`）を使います。標準の`RedisChannelLayer`はクラスターモード（Serverless）でグループへの配信がCROSSSLOTで拒まれました。試した結果はADR-0007にあります。設定は`backend/config/settings/base.py`の1か所です。
- Pub/Subの配信はキーに残らず、その時点で購読しているタスクにだけ届きます。届かなかったメッセージは、画面がつなぎ直して一覧を取り直すときに埋まります。
- ローカルとE2Eはdocker compose（CIではサービスコンテナ）のValkey、バックエンドの自動テストはメモリのchannel layerを使います。Pub/SubはDBの番号で分かれないので、E2Eはchannel layerの`prefix`を`e2e`にして、同じValkeyを使う開発のDjangoと配信を分けます。
- ElastiCacheは`infra/modules/aws/elasticache`で作り、stgとprdに置きます。
- 使用量に上限を付け、料金が増え続けないようにします。stgとprdはどちらもデータ1 GB、処理5000 ECPU/秒です（`infra/<env>/variables.tf`の`elasticache`）。channel layerはデータを残さないので、スナップショットは取りません。
- 接続したときと切れたときに、利用者のidとルームのidをログ（INFO）に出します。

### 3.2 メッセージの保存と配信

方針（決定）：メッセージの保存はRDS（PostgreSQL）、配信はElastiCacheと役割を分けます（[ADR-0001](../adr/0001-realtime-websocket-elasticache.md)）。

### 3.3 添付ファイルの処理

方針（決定）：Step Functionsの標準のワークフローを使い、添付ごとに1回実行します（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。実行を始めるのはAPIで、アップロードの完了とGuardDutyの検査の結果がそろった時点で始めます。1つのメッセージの複数の添付は添付ごとの実行が並んで動きます。詳しい流れは[Step 6の添付ファイルの設計](step6-attachments.md)の2と6.3にあります。理由は次のとおりです。

- 検査の結果とファイルの種類による分岐（Choice）、失敗時の再試行（Retry）、失敗の扱い（Catch）を、コードではなく定義として書けます。
- 処理の流れがAWSのコンソールで図として見えます。どこで失敗したかを説明しやすくなります。
- ECSのタスクを処理に使わないので、チャットの応答と重い処理（動画）が互いに影響しません。

ほかの案は次の2つです。

- ECSだけで処理する。Celeryなどのジョブの仕組みと、ワーカーのタスクとキューが要ります。
- S3のイベントからLambdaを直接呼ぶ。分岐、並列、失敗の扱いをLambdaの中に自分で書くことになります。

### 3.4 LambdaとAPI Gateway

方針（決定）：

- LambdaはStep Functionsの中のサムネイル作りと、表示用の画像と動画の作成、結果をAPIに知らせる処理に使います。どれもコンテナイメージのLambdaにします。動画の圧縮はffmpegが要り、1回の上限はLambdaの上限の15分です。添付できる動画の大きさは100 MBまでにします。
- GuardDutyの検査の結果のイベント（EventBridge）を受けてAPIに知らせる処理にも、Lambdaを使います（[ADR-0009](../adr/0009-attachment-processing-step-functions.md)）。
- プロフィール画像を作るLambda（`rc-avatar-image-<env>`）は、Step Functionsを通さず、APIが同期で呼びます（[ADR-0012](../adr/0012-avatar-without-step-functions.md)）。VPCの外に置き、実行ロールは`avatar-uploads/`の読み取りと削除、`avatars/`への書き込みだけを許します。
- API Gatewayは使いません。APIはALBとECSで受けます。入口を2つにすると、認証とWAFの設定が2か所に分かれるためです。

### 3.5 ネットワーク

方針（決定）：ECSのタスクとRDSとElastiCacheはプライベートサブネットに置きます。外への通信はパブリックサブネットのNATインスタンスが中継します。NATゲートウェイより料金を抑えるためです。prdはAZごとにNATインスタンスを1台置きます。

方針（決定）：ElastiCacheは1aと1cのプライベートサブネットに置きます。SG（`rc-elasticache-<env>`）でAPIのタスクのSGからの6379番だけを受けます。APIのタスクのSGもElastiCacheのSGへの6379番だけを送信で許します。マイグレーションのタスクはElastiCacheを使わないので、許しません。通信はTLS（`rediss://`）で、ServerlessではTLSが必須です。

### 3.6 マルチAZとバックアップ

方針（決定）：prdのRDSはマルチAZ配置（インスタンス、待機は1台）を常に有効にします。stgはシングルAZです。マルチAZ DBクラスターを選ばなかった理由は[ADR-0004](../adr/0004-prd-rds-multi-az-instance.md)にあります。Step 8でAWS FISかフェイルオーバーを伴う再起動で切り替えを起こし、切り替わるまでの時間とアプリへの影響を測ります。

方針（決定）：prdのRDSはAWS Backupで毎日バックアップを取り、35日残します。stgは取りません。

- 時刻は日本時間の19:00に始め、21:00までに終えます。RDSは止まっている時間（3:00〜11:30）にバックアップできないためです。RDS自身の自動バックアップ（22:00〜22:30）と重なると、AWS Backupは自動バックアップの写しを取り、バックアップの系統が分かれるので、重ねません。
- RDS自身の自動バックアップ（7日）も残し、7日以内の時点への復元に使います。
- ボールトはガバナンスモードでロックし、残す日数を7〜35日に限ります。計画を誤って短くしても、ジョブが失敗して気づけます。権限があればロックを外せるので、環境を片づけるときにボールトを消せます。コンプライアンスモードは猶予の期間を過ぎるとAWSも含めて誰もロックを外せず、復旧ポイントが残るあいだボールトを消せないので、使いません。
- 料金：AWS Backupで取ったRDSのスナップショットはRDSのバックアップの保存として請求されます。東京リージョンでは、DBのストレージ（prdは20 GB）と同じ量までは自動バックアップと合わせて無料で、超えた分が1 GB月あたり0.095 USDです（AWSの料金の一覧で2026-12-06に確かめた）。スナップショットは2つ目から増分なので、今のデータの量では無料の範囲に収まる見込みです。AWS Backupの料金の一覧には、RDSを普通のボールトに置く料金と、RDSの復元の料金の項目はありません。ボールトのロックは無料です。
- 復元の手順と試した結果は[RDSの復元のRunbook](../operations/rds-restore.md)にあります。

方針（決定）：添付ファイルのS3のバケット（`rc-attachments-<env>`）は、バックアップを取らず、バージョニングもしません（[Step 6の設計](step6-attachments.md)の6.1）。

- 添付のオブジェクトは作ってから90日で消える一時的なデータで、添付を消す機能も上書きもありません（キーは毎回新しいUUID）。
- 誤って消しうるのはTerraformの操作だけなので、バケットに`prevent_destroy`を付けて防ぎます。
- 同じバケットの`avatars/`のプロフィール画像は期限を付けずに残し、古い画像はAPIが消します。失っても利用者が上げ直せるので、バックアップは取りません。

方針（決定）：

- ECSのタスクとNATインスタンスは、prdでは2つのAZ（1aと1c）に置きます。stgは1aに1つずつです。

### 3.7 認証

方針（決定）：stgとprdのログインはCognitoのマネージドログイン（`auth.<環境のドメイン>`）で行い、DjangoがOIDCの認可コードのフローで結果を受け取って、Djangoのセッションを作ります。ルームのメンバーかどうかの判定は、DjangoがDBを見て行います。

方針（決定）：WebSocketの接続も同じドメインのセッションのCookieで認証します（[ADR-0007](../adr/0007-websocket-elasticache-serverless.md)）。次の接続は拒みます。

- Originが画面のオリジン（環境変数`APP_ORIGIN`）でない接続と、Originのない接続。Django Channelsの`OriginValidator`を使い、許すOriginを設定`WEBSOCKET_ALLOWED_ORIGINS`の1か所で決めます。ワイルドカードは使いません。
  - `ALLOWED_HOSTS`はALBのホストです。CloudFrontからALBに送るときにHostがALBの名前に変わるためです。画面のオリジンとは一致しないので、`ALLOWED_HOSTS`でOriginを検査する`AllowedHostsOriginValidator`は使いません。
  - ローカルはViteの開発サーバー（`http://localhost:5173`）、`vite preview`（`http://localhost:4173`）、Django（`http://localhost:8000`、`http://127.0.0.1:8000`）を許します。
- ログインしていない接続と、表示名を決めていない利用者の接続。HTTPのAPIと同じ条件です。
- ないルームと、ルームのメンバーでない接続。

つないだ後は、次のときに接続を閉じます（`backend/apps/rooms/consumers.py`、`backend/apps/rooms/signals.py`）。

- ログアウトしたとき：その利用者のすべての接続を閉じます。
- ルームのメンバーから外されたとき：その利用者の、そのルームの接続を閉じます。
- 接続から`WEBSOCKET_MAX_AGE_SECONDS`（1時間）たったとき。画面はつなぎ直し、そのときにセッションと所属を確かめ直します。セッションの期限切れはこれで反映します。

ログインの流れ：

1. 画面のログインのボタンはどの環境でもDjangoの入口`/api/login/?next=<元の画面の URL>`に飛ばします。
   - stgとprdでは、Djangoがstateとnonceをセッションに置き、Cognitoの`/oauth2/authorize`に飛ばします。
   - ローカルとテストでは、仮のログイン`/api/auth/login/`に飛ばします。画面は環境を知らなくて済みます。
2. Cognitoはログインと登録の画面を出します。HTMLは作らず、TerraformでCognitoが用意する既定の見た目のスタイルを付けます。
3. Cognitoは認可コードを付けて`/api/login/callback/`に戻します。Djangoは次のことをします。
   - stateを確かめる
   - クライアントシークレットを使ってコードをトークンに換える
   - IDトークンの署名、発行者、クライアントのID、期限、nonceを確かめる
   - `sub`で利用者を探し、いなければ作る
   - セッションを作り、元の画面に戻す
   - ライブラリはAuthlib（BSD-3-Clause）を使います。
4. OIDCのコールバックとログアウトの戻り先のURLは、Cognitoのアプリのクライアントに登録したもの（`https://<環境のドメイン>/api/login/callback/`と`https://<環境のドメイン>/`）だけです。CloudFrontからALBに送るときにHostがALBの名前に変わるので、DjangoはこれらのURLを環境変数`APP_ORIGIN`から組み立てます。

IDと表示名の決め方（詳しくは[IDと表示名の設計](user-id.md)）：

- Cognitoから受け取るのは`sub`とメールアドレスで、画面に出す名前はありません。メールアドレスを画面に出す名前にすると、同じルームの人にメールアドレスが見えます。
- 初めてログインした利用者を作るときに、サーバーが重複しない8文字のIDを振り、`username`に入れます。表示名（`display_name`）は空にします。
- `GET /api/me/`は表示名が決まっていないとき`display_name`をnullで返します。表示名は`PATCH /api/me/`で決め、何度でも変えられます。
- 表示名が決まっていない利用者はメンバーの追加で探せません。ルームとメッセージのAPIも使えず、403になります。

ログアウトの流れ：

- 画面のログアウトのボタンは`POST /api/logout/`（CSRFのトークンが要る）を呼びます。Djangoはセッションを終え、次に画面が移るURLを返します。
- stgとprdでは、Cognitoの`/logout`のURLを返します。Cognitoは自分のセッションも終えて、画面のトップに戻します。画面は応答の前にログアウトのボタンが消えても、このURLに移ります。
- Djangoのセッションを終えた後、Cognitoの`/logout`に移る前に止まると（通信が切れたなど）、Cognitoのセッションが残ります。Cognitoのセッションは最後にサインインしてから1時間で切れるので、その間にログインのボタンを押すと、パスワードを聞かれずにログインします。ログインのたびにサインインさせる（`prompt=login`）と手間が大きいので、この残り方は受け入れます。
- ローカルとテストでは画面のトップを返します。

方針（決定）：開発用の仮のログイン（`/api/auth/`）とDjangoの管理画面（`/admin/`）は、stgとprdのURLに含めません。ローカルとテストでだけ使います。

- どちらもユーザー名とパスワードで入る画面で、パスワードの試行回数の制限がありません。公開すると、総当たりを試されます。
- stgとprdのログインはCognitoで行い、試行回数の制限もCognitoが持つので、仮のログインは要りません。
- AWS上のデータを見たり直したりするときは、ECS Execでタスクの中の`python manage.py shell`を使います。

### 3.8 WAFとShield

方針（決定）：WAFのWeb ACLをstgとprdのCloudFrontに付けます（`infra/modules/aws/wafv2`）。CloudFront用なのでus-east-1に作ります。ALBは内部向けにし、CloudFrontのVPCオリジンからだけ受けるので、WAFを通らずにALBに届く道はありません（[ADR-0005](../adr/0005-alb-cloudfront-vpc-origin.md)）。

| 優先順 | ルール | 中身 |
|---|---|---|
| 0 | `ip-reputation` | AWSのマネージドルール`AWSManagedRulesAmazonIpReputationList`。攻撃やbotに使われているIPを止める |
| 1 | `rate-limit` | 1つのIPから5分に2000件を超えたら、下回るまで止める。値は、画面が3秒ごとにメッセージを取り直していたとき（Step 1〜4）の見積もり（1つの画面で5分に約100件）から決めたもの。見直しは保留している（[作業計画](../roadmap.md)の4章） |
| 2 | `common` | `AWSManagedRulesCommonRuleSet`。OWASPの上位の攻撃（XSS、大きすぎる本文など） |
| 3 | `known-bad-inputs` | `AWSManagedRulesKnownBadInputsRuleSet`。Log4jなどの既知の悪い入力 |
| 4 | `sqli` | `AWSManagedRulesSQLiRuleSet`。SQLインジェクション。誤検知を確かめるまで、止めずに数えるだけにする |

ルールの選び方、比べたほかのマネージドルール、WAFの料金と付ける場所の理由は[ADR-0006](../adr/0006-waf-cloudfront-managed-rules.md)にあります。

- どのルールにも当たらないリクエストは通します。
- 誤検知が出たルールは、マネージドルールの中のそのルールだけを止めずに数える（`rule_action_overrides`でCountにする）形で除外します。除外した理由はモジュールのコードのコメントに書きます。
- ログはus-east-1のCloudWatch Logs（`aws-waf-logs-rc-<env>`）に送り、30日残します。誤検知を調べるために止めたリクエストと数えたリクエストだけを残します。Cookie（セッションとCSRFのトークン）と`X-CSRFToken`ヘッダーの値はログとリクエストのサンプルの両方で置き換えます（データ保護）。
- Web ACLを付けるのは環境ごとにCloudFrontのディストリビューション1つだけです。ALBとCognitoのユーザープールには付けません。
- APIの応答をキャッシュしないことはWAFとは別にCloudFrontの設定で守っています（`/api/*`は`Managed-CachingDisabled`）。
- Shield Standardは追加の料金なしで自動的に有効です。Shield Advancedは月額の料金が高いため使いません。
- WAFの検知をSlackに通知することはStep 7で決めます。

### 3.9 監視と通知

方針（未決定）：

- CloudWatchのアラーム → SNS → Amazon Q Developer in chat applications（旧AWS Chatbot。AWSの通知をSlackに送るサービス）→ Slackの流れにします。
- 開発者に通知するもの：アラーム、Step Functionsの失敗、GuardDutyの検知、デプロイの成功と失敗
- CloudWatchのダッシュボードで、WebSocketの接続数、メッセージの遅延、添付ファイルの処理時間を見ます。

### 3.10 IaCと環境

方針（決定）：AWS Organizationsで次の5つのアカウントに分けます。

| アカウント | 役割 |
|---|---|
| management | 組織の管理、SCP（組織のアカウントに一律にかける権限の制限）、IAM Identity Center（人がログインする入口） |
| security | GuardDuty、Security Hubなどの検知の結果を集めて見る |
| log-archive | CloudTrailとアプリのログの写しを消せない形で保存する |
| stg | 検証用の環境 |
| prd | 本番用の環境 |

分ける理由は次のとおりです。

- stgの操作の誤りや権限の漏れが、prdに及ばないようにします。
- ログを別のアカウントに置くことで、stgやprdの権限を持つ人でも監査の記録を消せないようにします。

securityとlog-archiveのアカウントは、組織のアカウントの数の上限のため、まだ作れていません（[作業計画](../roadmap.md)の4章、#167）。

方針（決定）：Terraformは共通のモジュール（infra/modules/aws）と環境ごとのルート（infra/stg、infra/prd）に分けます。

方針（決定）：独自ドメインにはRoute 53で登録したドメインを使います。Cognitoのカスタムドメインと、ACMの証明書を使ったHTTPSを見せるためです。CloudFrontの既定のドメインでは、どちらも使えません。ドメイン名はDNSや証明書の公開ログで誰でも見られるため、秘密として扱わず、環境ごとのルートのlocalsに書きます。

ホストゾーンは、prdに親のドメインのゾーンを、stgに`stg.`のサブドメインのゾーンをTerraformで作ります。登録したドメインのネームサーバーはprdのゾーンのNSに向けます。stgのサブドメインはprdのゾーンに置いたNSレコードでstgのゾーンに委任します。このNSレコードの値はstgのoutput `name_servers_realtime_chat`なので、stgのゾーンを作り直したときはprdの値も書き換えます。ドメインのネームサーバーの設定はTerraformで管理せず、Route 53の「登録済みドメイン」の画面で人が変えます。

### 3.11 CI/CD

方針（決定）：GitHub Actionsを使います（`.github/workflows/`）。

- lint、型検査、テスト、ビルドを並列のジョブで動かす。変更のあった側のジョブだけを動かす
- Trivy（依存の脆弱性、秘密の値、DockerfileとTerraformの設定の検査）。terraform fmtとtflintはCIでは動かさず、手元の`make lint`（`lint-infra`）で動かす
- Trivyの結果をActionsのArtifactに残す
- ワークフローを変えたPRで、pinactでアクションがSHAで固定され、版のコメントがそのSHAと合っているかを確かめる
- コンテナイメージとLambdaのビルド、ECRへの登録、stgへの自動デプロイ、prdへの承認付きのデプロイ

方針（決定）：Terraformのstateは環境ごとのアカウントのS3に置き、planとapplyは手元から動かします。GitHub ActionsではTerraformを動かしません。PRを作る人が手元でplanを確かめ、stgはdevelopへ、prdはmainへのマージの後にapplyします。仕組みは[TerraformのCI/CD](cicd/terraform.md)に、この形を選んだ理由は[ADR-0010](../adr/0010-terraform-local-s3-backend.md)にあります。

方針（決定）：アプリはdevelopへのpushでstgに自動でデプロイし、mainへのpushでprdに承認付きでデプロイします。prdのデプロイはGitHubのEnvironment `prd`の承認の後に動き、stgでDBへの接続を確かめたイメージを同じダイジェストのままprdのECRに写して使います。mainからイメージを作り直しません。詳しくは[アプリのデプロイ](cicd/app-deploy.md)の「8. prdへのデプロイ」にあります。

### 3.12 SLOと障害の試験

方針（未決定）：

- SLO（Service Level Objective。サービスの品質の目標値）の例：「メッセージの送信APIの成功率99.5%（30日間）」「メッセージが相手の画面に届くまで2秒以内の割合が99%」。数値は作る段階で決めます。
- AWS FIS（Fault Injection Service。AWSが用意する、わざと障害を起こすサービス）で、ECSのタスクの停止やAZの障害を再現します。
- 結果をポストモーテム（障害の振り返りの記録）とRunbook（対応の手順書）に残します。

## 4. 費用

方針（決定）：月額の上限は細かく決めません。かわりに使わない時間のリソースを止めて料金を抑えます。

- 夜間と休日はEventBridge Scheduler（決めた時刻にAWSの操作を実行するサービス）でECSのタスク数を0にし、RDSとNATインスタンスを止めます。
- 止めている間は、CloudFrontがメンテナンスのページを返します。
- RDSは止めてから7日たつと自動で起動します。毎日起動するので、この上限にはかかりません。
- ElastiCacheはServerlessにし、時間外も動かしたままにします。止める機能がなく、消して作り直す仕組みを作っても安くなるのは月に約5.6 USDだけだからです（[ADR-0007](../adr/0007-websocket-elasticache-serverless.md)）。データは最小の100 MBで数えるので、stgは月に約7.4 USDと処理の料金です。夜間と休日のスケジュール（4.1）の対象に入れません。
- 止めている間にWebSocket（`/ws/*`）につなごうとすると、ALBが503を返し、CloudFrontがメンテナンスのページを返します。画面は接続に失敗したものとしてつなぎ直しを続けます。

### 4.1 動かす時間帯と止め方

方針（決定）：stgとprdは決めた時間帯だけ動かします。土日と祝日も同じです。

- stgとprd：日本時間の毎日12:00〜翌3:00。開発している間は、prdもstgと同じ時間帯に触るので、そろえます。公開するときにprdの時間帯を見直します

stg：

| 時刻（Asia/Tokyo） | 曜日 | 操作 |
|---|---|---|
| 3:00 | 毎日 | APIのサービスのタスク数を0にし、RDSとNATインスタンスを止める |
| 11:30 | 毎日 | RDSとNATインスタンスを起動する |
| 12:00 | 毎日 | APIのサービスのタスク数を1に戻す |

prd：

| 時刻（Asia/Tokyo） | 曜日 | 操作 |
|---|---|---|
| 3:00 | 毎日 | APIのサービスのタスク数を0にし、RDSとNATインスタンス（1aと1c）を止める |
| 11:30 | 毎日 | RDSとNATインスタンスを起動する |
| 12:00 | 毎日 | APIのサービスのタスク数を2に戻す（1aと1cに1つずつ） |

- 時間外に手で起動しても、次の止める時刻（3:00）に止まります。終日動かしたいときは、スケジュールを無効にします。
- RDSは止まっている間はバックアップをせず、バックアップ中は止められません。RDSのバックアップとメンテナンスは動いている時間帯に置きます。stgはバックアップが1:00〜1:30、メンテナンスが月曜2:00〜2:30、prdはバックアップが22:00〜22:30、メンテナンスが月曜23:00〜23:30です。
- prdのRDSはマルチAZ配置でも止められます。起動した後に主と待機のAZが入れ替わることがあります。
- RDSの起動には数分から10分ほどかかります。APIのタスクはNATを通ってイメージとシークレットを取り、RDSに接続するので、30分空けてから起動します。
- スケジュールは`infra/modules/aws/eventbridge_scheduler`にあり、AWSのAPIを直接呼ぶユニバーサルターゲット（`ecs:updateService`、`rds:stopDBInstance`など）を使います。時刻は`infra/<環境>/variables.tf`の`scheduler`で変えます。
- スケジュールの実行ロール（`rc-scheduler-<環境>`）が許すのは、その環境のAPIのサービスのタスク数の変更と、その環境のRDSとNATインスタンスの停止と起動だけです。
- ECSのサービスはecspressoが作り、Terraformでは扱いません。RDSとEC2は止まっているか動いているかをTerraformの設定に持ちません。このためTerraformのplanは、スケジュールが変えたタスク数や止めたインスタンスを戻そうとしません。
- 時間外に使うときと早めに止めるときは、手元から`make aws-up ENV=<環境>`と`make aws-down ENV=<環境>`で起動と停止をします（`scripts/aws_cost_cutter/README.md`）。

メンテナンスのページ：

- `frontend/maintenance.html`を画面のデプロイでS3のバケットの直下に置きます。
- ページに出す時間帯はビルドのときに環境変数`VITE_SERVICE_HOURS`で入れます。値はデプロイのワークフロー（deploy-stgなど）が環境ごとに渡すので、ほかの環境のURLや時間帯はページに入りません。渡さないビルドでは、時刻の代わりに「決めた時間帯」と出します。
- APIのタスクが0のとき、ALBは503を返します。CloudFrontはオリジンが502、503、504を返したとき、このページを503で返します（カスタムエラーレスポンス）。エラーの応答は10秒だけキャッシュするので、起動した後すぐに戻ります。
- 画面（`index.html`とassets）はS3から返るので、止めている間も開けます。画面のAPIのクライアントは502、503、504でHTMLが返ったら、メンテナンスのページへ移ります。

止めている間の制約：

- 止めている間に`backend/`を変えるPRをdevelopにマージすると、deploy-stgはRDSが止まっているのを見て、ECSを変えずに失敗で終えます（`docs/design/cicd/app-deploy.md`の手順0）。画面のジョブも動きません。起動してからdeploy-stgをdevelopでRun workflowして動かし直します。

マルチAZやバックアップなど、可用性を示すための構成は、料金を理由に省きません。
