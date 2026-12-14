# アプリのデプロイ

作成日：2026-12-05

バックエンド（Django）を ECS に、フロントエンドを S3 と CloudFront にデプロイする仕組みです。フロントエンドは「7. フロントエンドのデプロイ」に、prd へのデプロイは「8. prd へのデプロイ」にあります。Terraform の plan と apply は [Terraform の CI/CD](terraform.md) にあります。

## 1. Terraform と ecspresso の分担

| 管理するもの | 道具 | 場所 |
|---|---|---|
| ECS のタスク定義とサービス | [ecspresso](https://github.com/kayac/ecspresso) | `backend/ecspresso/<タスク>/<env>/` |
| それ以外の AWS のリソース | Terraform | `infra/modules/aws/` の、AWS のコンソールのサービスごとのモジュール（下の表） |

| モジュール | 作るもの |
|---|---|
| `ecr`（中身は `ecr_unit`） | ECR のリポジトリとライフサイクルポリシー。リポジトリ1つ分の設定を `ecr_unit` にまとめ、`ecr` がアプリごとに呼ぶ。残し方は下の「ECR のイメージの残し方」 |
| `alb` | 内部向けの ALB、ターゲットグループ、リスナー |
| `ecs` | ECS のクラスター（キャパシティプロバイダー、ECS Exec のログ、Container Insights） |
| `security_group` | ALB、API のタスク、マイグレーションのタスク、RDS、ElastiCache（`elasticache_enabled` が true の環境だけ）の SG |
| `elasticache` | WebSocket の配信（channel layer）に使う ElastiCache Serverless（Valkey）。stg と prd に置く |
| `iam_role` | タスクの実行ロール（API 用とマイグレーション用）、API のタスクロール（ECS Exec と、DB への IAM 認証の接続）、デプロイ用のロール |
| `cloudwatch_log_group` | タスクのロググループ |
| `secrets_manager` | Django の `SECRET_KEY` と、Cognito のアプリのクライアントシークレットのシークレット |
| `cognito` | Cognito のユーザープール、マネージドログインのドメインとその A レコード、Django 用のアプリのクライアントと見た目のスタイル |
| `parameter_store` | ecspresso が読む値（`/realtime-chat/<env>/ecspresso/*`）と、フロントエンドのデプロイが読む値（`/realtime-chat/<env>/frontend/*`） |
| `s3` | フロントエンドのバケット（パブリックアクセスをすべてブロックし、CloudFront の OAC からだけ読ませる） |
| `cloudfront` | 画面と API を1つのドメインで配信するディストリビューション、OAC、ALB への VPC オリジン、画面の URL に `index.html` を返す CloudFront Functions。`websocket_enabled` が true の環境では `/ws/*` の経路も作る |
| `wafv2` | CloudFront に付ける WAF の Web ACL（us-east-1）と、そのログのロググループ |

- タスク定義には、デプロイのたびに変わるイメージのタグが入ります。タスク定義を ecspresso に任せるので、イメージのタグを Terraform のコードに書かずに済み、Terraform の plan がタグを戻そうとすることもありません。
- ecspresso の定義は、環境ごとの値を Terraform が置いた Parameter Store から `{{ ssm }}` で読みます。リポジトリにはアカウント ID やリソースの ID を書きません。

| Parameter Store の名前 | 中身 | 書くもの |
|---|---|---|
| `/realtime-chat/<env>/ecspresso/*` | サブネット、SG、ターゲットグループ、ロール、DB の接続先、シークレットの ARN、Cognito の発行者の URL とマネージドログインの URL とクライアントの ID、channel layer の接続先 | Terraform（`infra/modules/aws/parameter_store`） |
| `/realtime-chat/<env>/backend/image-tag` | デプロイするイメージのタグ（commit の SHA の先頭12文字） | デプロイのワークフロー、または `make update-image-tag` |
| `/realtime-chat/<env>/backend/verified-image-tag` | DB への接続を確かめ終えたイメージのタグ。deploy-prd は stg のこの値のイメージを写す | デプロイのワークフロー（「3. 流れ」の手順5） |
| `/realtime-chat/<env>/backend/verified-task-definition` | DB への接続を確かめ終えたタスク定義の ARN（リビジョンまで）。サービスの更新か DB の確認に失敗したときの戻す先と、手順を省くかの判定に使う | デプロイのワークフロー（「3. 流れ」の手順5） |

### ECR のイメージの残し方

ECR のライフサイクルポリシーは、タグ、push の日時、数でイメージを選んで消します。ECS で動いているかどうかは見ません。そこで、デプロイが成功したイメージに `deployed-<タグ>` のタグを足し、ほかのイメージとは別に数を決めて残します。

| 優先度 | 対象 | 残す数（stg） |
|---|---|---|
| 1 | `deployed-` のタグのイメージ | 新しいほうから5個 |
| 2 | すべてのイメージ（`deployed-` のタグのものと、タグのないものを含む） | 新しいほうから5個。6個目より古いものを消す。ただし `deployed-` のタグのイメージは消さない |

- `deployed-` のタグのイメージは、優先度2のルールでは消えません。デプロイに失敗した push が続いても、前にデプロイしたイメージは残ります。
- 優先度2のルールは、`deployed-` のタグのイメージも数に入れます。新しいほうの5個がデプロイしたイメージなら、タグが `deployed-` でないイメージはすべて消えます。デプロイしていないイメージを決まった数だけ残す仕組みではありません。
- 数は push した日時の新しい順に数えます。後からタグを足しても push の日時は変わりません。
- 前の版に戻すときは、戻す変更を revert する commit を develop に入れ、新しいイメージとしてデプロイします。古い commit の run を動かし直して戻すと、そのイメージは push の日時が古いので、後のデプロイで数から押し出されて消えます。動いているイメージが消えると、タスクを入れ替えるときにイメージを取得できません。

## 2. ecspresso の定義

ecspresso の定義は、デプロイするイメージを作るアプリのフォルダ（`backend/`）に置きます。タスク定義のコマンド、ポート、環境変数はアプリのコードに合わせて変わるので、コードと一緒に変更して確かめます。フロントエンドは S3 と CloudFront で配信し、ECS を使わないので、ecspresso の定義はありません。

名前の付け方：ECR のリポジトリ（`rc-backend-<env>`）とイメージのタグは、`backend/` から作るイメージ1つに付けます。ECS のサービス、タスク定義、SG、タスクロール、ロググループ、ターゲットグループは、そのイメージで動かすタスクごとに `rc-api-<env>`、`rc-db-migrator-<env>` のように名前を付けます。`backend/` から動かすタスクが増えたら、タスクごとにフォルダと名前を足します。

| フォルダ | 使い方 | 中身 |
|---|---|---|
| `backend/ecspresso/api/stg/` | `ecspresso deploy` | API のサービス `rc-api-stg`。stg は FARGATE_SPOT、タスク数 1、ECS Exec を有効にする。FARGATE_SPOT はタスクを止める2分前に SIGTERM を送るので、コンテナの `stopTimeout` を上限の120秒にして、処理中のリクエストを終える時間を取る |
| `backend/ecspresso/db-migrator/stg/` | `ecspresso run` | タスク定義 `rc-db-migrator-stg`。`python manage.py migrate` と `python manage.py grant_app_db_user` を1回だけのタスクとして動かす。中断されないよう FARGATE で動かす |
| `backend/ecspresso/api/prd/` | `ecspresso deploy` | API のサービス `rc-api-prd`。stg との違いは、FARGATE（Spot を使わない）、タスク数 2、ホスト名（`horohoro-dev-rc.com`）、Parameter Store のパス（`/realtime-chat/prd/`）。Fargate のサービスは、タスクを AZ に散らして置くので、2つのタスクは 1a と 1c のプライベートサブネットに分かれる |
| `backend/ecspresso/db-migrator/prd/` | `ecspresso run` | タスク定義 `rc-db-migrator-prd`。stg と同じ形で、値を `/realtime-chat/prd/` から読む |

API とマイグレーションのタスクは、同じイメージを使います。Django の `SECRET_KEY` は、Terraform が作った Secrets Manager のシークレットから入れます。

API のタスクには、Cognito のログインの設定も入れます（マイグレーションのタスクには入れません）。

| 環境変数 | 値の出どころ |
|---|---|
| `APP_ORIGIN` | タスク定義に書く（`https://stg.horohoro-dev-rc.com`）。ログインのコールバックとログアウトの戻り先の URL を組み立てる |
| `COGNITO_ISSUER`、`COGNITO_DOMAIN_URL`、`COGNITO_CLIENT_ID` | Parameter Store の `cognito-issuer`、`cognito-domain-url`、`cognito-client-id` |
| `COGNITO_CLIENT_SECRET` | Secrets Manager の `realtime-chat/<env>/backend/cognito-client-secret`。ARN は Parameter Store の `cognito-client-secret-arn`。読めるのは API の実行ロールだけ |

- クライアントシークレットの値は Cognito が作り、Terraform は `aws_cognito_user_pool_client` の属性として受け取って Secrets Manager に入れます。そのため、値は Terraform の state にも残ります。
- Cognito の値を足したときは、Terraform の apply を先に済ませてから、API をデプロイします（下の「流れ」の最後の項目）。

API のタスクには、WebSocket の配信に使う Valkey の接続先も入れます。

| 環境変数 | 値の出どころ |
|---|---|
| `CHANNEL_LAYER_URL` | Parameter Store の `channel-layer-url`。Terraform が ElastiCache Serverless の接続先から `rediss://<ホスト>:<ポート>` を作って置く |

- Serverless は、パスワードや IAM の認証を使わずに受けます。SG で API のタスクからだけ受けるので、タスクロールに ElastiCache の権限は要りません。デプロイ用のロールは `/realtime-chat/<env>/ecspresso/*` を接頭辞で読めるので、パラメーターを足してもロールは変えません。
- `channel-layer-url` を足したときは、Terraform の apply を先に済ませてから、API をデプロイします（下の「流れ」の最後の項目）。

DB には、タスクごとに別の利用者で接続します。

| タスク | DB の利用者 | 認証 | 権限 |
|---|---|---|---|
| マイグレーション | RDS のマスター | パスワード。RDS が管理するマスターのシークレットの JSON のキー（`username`、`password`）から、ECS が環境変数 `DB_USER`、`DB_PASSWORD` に入れる。このシークレットを読めるのは、マイグレーションの実行ロール（`rc-db-migrator-task-execution-<env>`）だけ | テーブルの所有者 |
| API | アプリ用の利用者（stg は `rc_app`。名前は `infra/<env>/variables.tf` の `rds.app_username`） | RDS の IAM 認証。接続するたびに、タスクロールの権限（`rds-db:connect`）で15分有効のトークンを作る。パスワードはない | `public` スキーマのテーブルの読み書き。テーブルの作成、変更、削除はできない |

- RDS が管理するマスターのパスワードは、RDS が7日ごとに変えます。ECS がシークレットを環境変数に入れるのはタスクの起動のときだけなので、長く動く API のタスクがマスターのパスワードで接続すると、パスワードが変わった後の新しい接続が失敗します。そのため API は IAM 認証で接続し、パスワードを持ちません。マイグレーションのタスクは、デプロイのたびに起動して数分で終わります。
- アプリ用の利用者は、マイグレーションのタスクが `grant_app_db_user` で作り、権限を付けます。何度動かしてもかまいません。利用者の名前は、Parameter Store の `db-app-user` から環境変数 `DB_APP_USER` に入れます。
- API は、環境変数 `DB_IAM_AUTH=true` のとき、`apps.database.backends.iam_postgresql` の DB バックエンドで接続します（`backend/config/settings/deployed.py`）。

## 3. 流れ

develop への push で `.github/workflows/deploy-stg.yml` が動きます。対象は `backend/`（ecspresso の定義を含む）、`frontend/`、このワークフロー、`.github/actions/`、`.github/scripts/` が変わったときです。Actions の画面から手で動かすこともできます（develop を選んだときだけ）。

deploy-stg と deploy-prd に共通の手順は、composite action とスクリプトにあります。イメージの用意（stg はビルド、prd は stg から写す）と、ロールの引き受けは、それぞれのワークフローに書きます。引き受けるロールと回数が、環境ごとに違うためです。

| 場所 | 中身 |
|---|---|
| `.github/actions/backend-plan` | 動かす手順を決める（同じフォルダの `plan.sh`、下の「変更がない手順を省くとき」）。デプロイするときは、RDS が `available` かを確かめる（手順0） |
| `.github/actions/backend-deploy` | 手順2〜6 |
| `.github/actions/frontend-plan` | 画面を配置するかを決める（同じフォルダの `plan.sh`、「7. フロントエンドのデプロイ」の手順1） |
| `.github/actions/frontend-publish` | 画面を S3 に置き、CloudFront のキャッシュを消す（「7. フロントエンドのデプロイ」の手順3〜10） |
| `.github/actions/setup-ecspresso` | 版とチェックサムを固定した ecspresso を入れる |
| `.github/scripts/get-optional-parameter.sh` | Parameter Store の値を読む。パラメーターがないときは空にする |

環境ごとの値（クラスター、サービス、Parameter Store の名前、ecspresso の設定のファイル）は、ワークフローが action の inputs で渡します。ecspresso の版とチェックサムは `setup-ecspresso` にあります。

`backend`（下の1〜6）と、画面の `frontend`、`frontend-build`、`frontend-publish`（「7. フロントエンドのデプロイ」）のジョブが、毎回この順に動きます。画面のジョブは `backend` が成功したときだけ動くので、新しい画面が、まだ配置されていない API を呼ぶことはありません。`backend` が失敗したときは、画面も前の版のままです。どちらのジョブも、前に配置し終えた commit と今の commit の差分を見て、変わっていなければ配置を省きます。

| ジョブ | 前に配置し終えた commit の置き場所 |
|---|---|
| `backend` | サービスが動かしているイメージのタグ（commit の SHA の先頭12文字） |
| `frontend` | Parameter Store の `/realtime-chat/<env>/frontend/deployed-commit`（ワークフローが配置の後に書く） |

push の前の commit（`github.event.before`）との差分では決めません。デプロイの run は1つずつ順に動き、前の run を待っている run は、後から来た run に置き換えられます。たとえば、`backend/` だけを変えた push の run が待っている間に、`frontend/` だけを変えた push が来ると、前の run は動きません。後の run が直前の push との差分だけを見ると、`backend/` の変更が配置されずに残ります。配置し終えた commit と比べれば、置き換えられた run の変更も配置します。

`backend` のジョブは次のとおりです。手順5で DB への接続を確かめる理由と、ジョブ全体の流れの要約は、[ADR-0008](../../adr/0008-deploy-db-check-and-rollback.md) にあります。

0. RDS の状態を見て、`available` でなければ、何も変えずに失敗で終える。stg を止めている時間帯（`docs/design/architecture.md` の 4.1）は NAT も止まっていて、API のタスクはイメージもシークレットも取れない。起動した後（`make aws-up ENV=stg` か、12:00 の起動のスケジュール）に、Actions の画面で deploy-stg を develop で動かす（Run workflow）
1. イメージをビルドし、commit の SHA の先頭12文字をタグにして ECR に push する。タグは書き換えられないので、同じ commit のイメージが ECR にあれば push しない。ビルドのレイヤーは GitHub Actions のキャッシュに週ごとに置き、依存が変わらなければ依存を入れる層を作り直さない。週が変わると全部の層を作り直し、Debian の更新を入れる
2. タグを `/realtime-chat/stg/backend/image-tag` に書く
3. `ecspresso run` でマイグレーションとアプリ用の DB の利用者の権限付与を動かし、終わるのを待つ。失敗したら、ここで止まる
4. `ecspresso deploy` でサービスを新しいタスク定義に更新し、安定するまで待つ。サービスがまだないときは、`ecspresso deploy` がサービスを作る。失敗したら（安定を待つ間の時間切れを含む）、手順5と同じようにサービスを戻す
5. サービスが使っているタスク定義で、`python manage.py migrate --check` を1回だけのタスクとして動かす。API の利用者で DB に接続でき、適用していないマイグレーションがないことを確かめる。ALB のヘルスチェックは DB を使わないので、DB に接続できなくてもサービスは安定する。ここで失敗したら、サービスを、`/realtime-chat/stg/backend/verified-task-definition` のタスク定義（前に DB への接続を確かめ終えたもの）に戻し、`image-tag` をそのタスク定義のイメージのタグに書き戻し、安定するまで待ってから、ワークフローを失敗で終える。値がないとき（サービスを作ったばかりのときや、パラメーターを消したとき）は戻さない。成功したら、タグを `/realtime-chat/stg/backend/verified-image-tag` に、確かめたタスク定義の ARN を `verified-task-definition` に書く
6. サービスが動かしているイメージに `deployed-<タグ>` のタグを足す。同じイメージにタグを足すだけで、push し直さない（「ECR のイメージの残し方」）

push で動いたときは、変更のない手順を省きます（下の「変更がない手順を省くとき」）。

- デプロイは同時に1つだけ動きます。後から来たものは、前のものが終わるのを待ちます。待っている run は1つだけで、さらに後から来た run に置き換えられます。
- ECS のサービスとタスク定義を変えるのは、このワークフローだけです。Terraform はサービスを持たず、停止と起動のスケジュールはタスクの数だけを変えます。コンソールや手元からサービスを更新しない運用なので、ワークフローの外での変更は検知しません。
- サービスはデプロイのサーキットブレーカーを有効にしているので、新しいタスクが起動しないときは直前のデプロイのタスク定義に戻ります。そのタスク定義は DB への接続を確かめたものとは限りません。手順4が失敗で終わったときは、ワークフローが `verified-task-definition` に戻し直します。タスクが起動して DB に接続できないときは、サーキットブレーカーでは戻らないので、手順5でワークフローが戻します。
- ジョブの `timeout-minutes` を超えて止められたときは、戻す手順も動きません。次の run が、サービスのタスク定義と `verified-task-definition` の違いに気づいて、すべての手順を動かします（「変更がない手順を省くとき」）。
- 手順5で戻した後も、DB は手順3のマイグレーションを適用した状態のままです。
- 手順5の戻す処理は、Run workflow で `fail_db_check` を選ぶと試せます。先に `fail_db_check` を選ばずに一度成功させ、`verified-task-definition` に ARN が入っていることを確かめてから試します。値がないと戻しません。DB への接続の確認を、終了コード 1 で終わるコマンドに差し替えます。サービスは新しいタスク定義に更新された後、`verified-task-definition` のタスク定義に戻り、run は失敗で終わります。Run workflow のボタンは、ワークフローが既定のブランチ（main）にあるときだけ画面に出ます。ないときは `gh workflow run deploy-stg.yml --ref develop -f fail_db_check=true` で動かします。
- マイグレーションが成功してサービスの更新が失敗したときは、DB だけが新しい状態になります。マイグレーションは、前の版のアプリでも動くように書きます。
- タスク定義が新しい Parameter Store の値やロールの権限を使うときは、Terraform の apply を先に済ませます。値がないと、`ecspresso run` がタスク定義を作れずに止まります。apply の後に、Actions の画面で deploy-stg を develop で動かします（Run workflow）。失敗した run を動かし直すと、その run の commit をデプロイするので、後に新しい commit をデプロイし終えていると、古い commit に戻ります。

### 変更がない手順を省くとき

push で動いたときは、サービスが今動かしているイメージのタグ（commit の SHA の先頭12文字）の commit と、今の commit の差分を見て、動かす手順を決めます。サービスのイメージは、マイグレーションが成功した後にしか入れ替わらないので、その commit までのマイグレーションは DB に反映済みです。

| 変わったもの | 動かす手順 |
|---|---|
| イメージに入るファイルも、DB に関わるファイルも変わっていない | 手順6だけ（サービスが動かしているイメージにタグがなければ付ける）。手順0も省くので、stg を止めている間も成功する |
| イメージに入るファイルだけが変わった | 手順3（マイグレーション）を省き、ほかはすべて |
| DB に関わるファイルが変わった | すべて |

イメージに入るファイルは、Dockerfile が COPY するものと、API のサービスとタスク定義です。

| イメージに入るファイル | DB に関わるファイル |
|---|---|
| `backend/Dockerfile`、`backend/.dockerignore` | `backend/apps/*/migrations/`（アプリのマイグレーション） |
| `backend/manage.py` | `backend/apps/database/`（DB の利用者の権限付与のコマンドと、DB バックエンド） |
| `backend/config/` | `backend/config/settings/`（`INSTALLED_APPS` が変わると、動かすマイグレーションが変わる） |
| `backend/apps/` | `backend/pyproject.toml`、`backend/uv.lock`（Django などの更新で、ライブラリのマイグレーションが増えうる） |
| `backend/pyproject.toml`、`backend/uv.lock` | `backend/ecspresso/db-migrator/`（マイグレーションのタスク定義） |
| `backend/ecspresso/api/` | |

- `backend/tests/`、`backend/Makefile`、`backend/README.md`、このワークフロー、文書だけを変えたときは、デプロイを省きます。
- 手で動かしたとき（Run workflow）、サービスがないとき、サービスのイメージのタグの commit が見つからないときは、すべての手順を動かします。
- サービスのタスク定義の ARN が `verified-task-definition`（手順5で DB への接続を確かめ終えたタスク定義）と違うときも、すべての手順を動かします。手順4でサービスを更新した後、手順5が終わる前に run が止まると、サービスは確かめていないタスク定義で動いています。このとき差分だけで決めると、次の run は手順5を省いて成功し、`frontend` のジョブも動きます。値がまだないとき（最初の run）も、すべての手順を動かします。
- タスク定義の ARN（リビジョンまで）で比べるので、同じタグのまま、環境変数やロールだけを変えたタスク定義で止まったときも、確かめていないことが分かります。
- サービスのイメージのタグが `verified-image-tag` と違うときも、すべての手順を動かします。手順5は、タグとタスク定義を順に書くので、間で止まると2つの値がそろいません。deploy-prd は `verified-image-tag` のイメージを写すので、そろうまで動かし直します。
- 手順4、5で戻す先も、この run の前にサービスが使っていたタスク定義ではなく、`verified-task-definition` です。前の run が手順4の後、手順5の前に止まっていても、確かめていないタスク定義に戻りません。`verified-task-definition` を消すと戻す先がなくなるので、消したときは、`fail_db_check` を選ばずに一度成功させて記録を作り直します。
- マイグレーションを省いて、適用していないマイグレーションが残っていたときは、手順5の `migrate --check` が失敗し、サービスを前のタスク定義に戻します。そのときは Run workflow で動かし直すと、マイグレーションを動かします。
- デプロイを省いたときは、Parameter Store の `image-tag` も書き換えません。サービスが動かしているイメージのタグのままです。手順4、5でサービスを戻したときも、`image-tag` を戻す先のイメージのタグに書き戻すので、サービスが動かしているイメージのタグと同じになります。書き戻す前に run が止まると、`image-tag` に確認に失敗したタグが残ります。`image-tag` を読むのは ecspresso だけで、デプロイする run は最初に `image-tag` を書き直すので、デプロイには影響しません。

## 4. デプロイ用のロール

ワークフローは GitHub Actions の OIDC で、ロール `github-deploy-<env>` を引き受けます。Terraform の権限は付けず、アプリのデプロイに要る権限だけを付けます。

| 項目 | 内容 |
|---|---|
| 引き受けられるジョブ | stg：`repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:ref:refs/heads/develop`（完全一致）。GitHub の OIDC のトークンの `sub` には、名前のあとに数字の ID が付く。ID は `infra/<env>/variables.tf` の locals に書く。ジョブに `environment` を付けると `sub` の形が変わり、引き受けられなくなる。prd は「8. prd へのデプロイ」 |
| ECR | ログインと、バックエンドのリポジトリへの push、デプロイしたイメージへのタグの追加 |
| RDS | stg の DB インスタンスの状態の読み取り（手順0） |
| Parameter Store | イメージのタグ（`image-tag`、`verified-image-tag`）と、確かめ終えたタスク定義（`verified-task-definition`）の読み書きと、`/realtime-chat/<env>/ecspresso/*` の読み取り |
| ECS | タスク定義の登録、stg のクラスターのサービスの作成と更新、更新が終わるまでの待機（サービスのデプロイの読み取り）、マイグレーションと、DB への接続の確認の1回だけのタスクの実行 |
| IAM | タスクの実行ロール（API 用とマイグレーション用）とタスクロールの `iam:PassRole`（`ecs-tasks.amazonaws.com` に渡すときだけ） |
| CloudWatch Logs | 1回だけのタスクのログの読み取り |
| S3 | フロントエンドのバケットの一覧、オブジェクトの書き込みと削除。ほかのバケットには触れない |
| CloudFront | stg のディストリビューションのキャッシュの削除と、削除の状態の読み取り |
| Parameter Store（フロントエンド） | `/realtime-chat/<env>/frontend/*` の読み取り（バケットの名前、ディストリビューションの ID、配置し終えた commit）と、`deployed-commit` の書き込み |

デプロイ用のロールは、マイグレーションの実行ロールを渡せるので、マスターのシークレットを環境変数に入れるタスクを動かせます。デプロイ用のロールを引き受けられるのは develop ブランチのジョブだけなので、develop に入るコードは PR のレビューを通します。

ロールの ARN は、リポジトリの Secrets の `AWS_DEPLOY_ROLE_ARN_STG` に置きます。値は infra/stg の output `role_arn_github_deploy` です。

## 5. 最初のデプロイ

1. Terraform の変更を develop にマージし、stg に手元から apply する（[Terraform を手元から動かす手順](../../operations/terraform-local.md)）
2. output `role_arn_github_deploy` の値を、リポジトリの Secrets の `AWS_DEPLOY_ROLE_ARN_STG` に入れる
3. Actions の画面で deploy-stg を develop で動かす（Run workflow）。マージのときに動いた run は、Secrets がないので失敗している
4. ターゲットグループのターゲットが healthy になったことを確かめる

## 6. 手元からの操作

ecspresso の定義の確かめや、ECS Exec でタスクに入るときに使います。手元に ecspresso と、ECS Exec のための Session Manager plugin が要ります。

AWS の認証は IAM Identity Center で行います。プロファイル `realtime-chat-stg` は、`aws configure sso --profile realtime-chat-stg` で、アカウント `realtime-chat-stg` とロール `rc-admin-stg` を選んで作ります。`aws-login` は `backend/Makefile` にあります。

```bash
make -C backend aws-login ENV=stg
```

ecspresso は環境変数 `AWS_PROFILE` のプロファイルを使います。`make` の中で決めたプロファイルはシェルに残らないので、リポジトリの一番上のフォルダで指定してから動かします。

```bash
export AWS_PROFILE=realtime-chat-stg AWS_REGION=ap-northeast-1
```

```bash
ecspresso diff --config backend/ecspresso/api/stg/ecspresso.yml
```

```bash
ecspresso exec --config backend/ecspresso/api/stg/ecspresso.yml --command "python manage.py check --deploy"
```

## 7. フロントエンドのデプロイ

### 配信の形

画面と API を、1つのドメイン（stg は `stg.horohoro-dev-rc.com`）の CloudFront で受けます。画面は同じオリジンの `/api/` を呼ぶので、セッションの Cookie と CSRF のトークンがそのまま使えます。

| パス | オリジン | キャッシュ | そのほか |
|---|---|---|---|
| `/api/*` | 内部向けの ALB に、VPC オリジンを通して HTTPS（オリジンのドメイン名は `alb.stg.horohoro-dev-rc.com`） | しない | すべての HTTP メソッド、ヘッダー、Cookie、クエリ文字列を送る。Host はオリジンの名前にする。応答は書き換えない |
| `/ws/*` | `/api/*` と同じ ALB | しない | WebSocket。メソッドは GET と HEAD だけ。ヘッダー（WebSocket のヘッダーと Origin を含む）、Cookie、クエリ文字列を送り、Host はオリジンの名前にする。ALB のアイドルタイムアウトは 60 秒のままで、画面が 30 秒ごとに ping を送る（[ADR-0007](../../adr/0007-websocket-elasticache-serverless.md)） |
| それ以外 | S3 のバケット（OAC で読む） | オブジェクトの `Cache-Control` に従う | CloudFront Functions が、パスの最後の部分に `.` がない URL（`/`、`/rooms/1` など）を `/index.html` に書き換える。AWS の管理するセキュリティのヘッダーを付ける |

- http は受け付けず、https だけで受けます。http で来たリクエストには、CloudFront が 403 を返します。証明書は us-east-1 の ACM のもの（`stg.horohoro-dev-rc.com` と `auth.stg.horohoro-dev-rc.com`）です。
- 画面の URL を `index.html` にする処理は、S3 の振る舞いにだけ付けた CloudFront Functions で行います。ディストリビューションのエラーページの設定は `/api/*` の応答にも効くので使いません。
- Host を ALB の名前にするので、Django の `ALLOWED_HOSTS` は `alb.stg.horohoro-dev-rc.com` です。ブラウザが送る Origin は `https://stg.horohoro-dev-rc.com` なので、`CSRF_TRUSTED_ORIGINS` に入れます（`backend/ecspresso/api/stg/ecs-task-def.json`）。
- S3 のバケットは、ディストリビューション1つからの `s3:GetObject` だけを許します。オブジェクトの URL に直接つなぐと 403 になります。一覧を許さないので、ないファイルを CloudFront から読んだときも 403 になります。
- ALB は内部向けで、プライベートサブネットに置きます。SG で、CloudFront が VPC オリジンのために VPC に作る SG（`CloudFront-VPCOrigins-Service-SG`）からの HTTPS だけを受けます。インターネットから ALB には届きません（[ADR-0005](../../adr/0005-alb-cloudfront-vpc-origin.md)）。
- ディストリビューションには WAF の Web ACL を付けます。ルールは[構成の全体像](../architecture.md)の 3.8 にあります。

### 流れ

画面のデプロイは、3つのジョブで動きます。

| ジョブ | AWS のロール | すること |
|---|---|---|
| `frontend` | 引き受ける | 下の1。git と aws コマンドだけを動かす |
| `frontend-build` | 引き受けない | 下の2。依存のパッケージを入れてビルドし、`dist/` を成果物（artifact）として渡す |
| `frontend-publish` | 引き受ける | 下の3〜10。リポジトリのスクリプトと aws コマンドだけを動かす |

依存のパッケージ（pnpm install で入るコード）は、ロールの認証情報があるジョブでは動きません。乗っ取られたパッケージがビルドに入っても、デプロイ用のロールの権限は使えません。ただし、そのパッケージが作った画面のファイルは S3 に置かれます。

1. Parameter Store の `/realtime-chat/stg/frontend/deployed-commit` から、前に配置し終えた commit を読み、今の commit との `frontend/` とワークフローのファイルの差分を見る。ワークフローは、ビルドに渡すメンテナンスのページの時間帯（`VITE_SERVICE_HOURS`）を持つ。差分がなければ、2〜10を省いて終わる。手で動かしたとき、値がないとき、値が `deploying` のとき、その commit が見つからないときは、配置する
2. `pnpm run build`（型検査と vite build）で `frontend/dist/` を作る
3. Parameter Store の `/realtime-chat/stg/frontend/bucket-name` と `cloudfront-distribution-id` から、配置先を読む
4. `deployed-commit` に `deploying` を書く
5. `assets/` の下のファイルを置く。名前に中身のハッシュが付くので、`Cache-Control: public, max-age=31536000, immutable` を付ける
6. `dist/assets/` にあるファイルと、もう S3 にないファイルの、消す予定の印を消す（`prune-frontend-assets.sh unmark`）。新しい `index.html` を置く手順7より前に消すので、手順7の後に run が止まっても、公開した `index.html` が指すファイルに古い印は残らない
7. ほかのファイル（`index.html` など）を置く。`Cache-Control: no-cache` を付け、ブラウザに毎回確かめさせる。CloudFront は、キャッシュのポリシー（Managed-CachingOptimized）の最小の TTL の1秒だけキャッシュする。その後、`assets/` と `_deploy/` の外で `dist/` にないファイルを消す。`_deploy/` の印は、手順6と手順9で扱う
8. CloudFront の `/index.html` のキャッシュを消し、終わるまで待つ。画面の URL は CloudFront Functions が `/index.html` に書き換えてからキャッシュを引くので、このパスだけを消せば足りる
9. `assets/` で `dist/assets/` にないファイルを、7日おいてから消す（`prune-frontend-assets.sh retire`）。古い `index.html` を開いたままの画面は、その `index.html` が指すファイルを後から読むためです
   - 初めて見つけたときに `_deploy/superseded/assets/<名前>` に空の印を置き、印の LastModified から7日たった後のデプロイで、ファイルと印を消す。ファイルの LastModified はアップロードの時刻で、`dist/` からなくなった時刻ではないので使わない
   - 新しい `index.html` を公開した後にだけ、印を置き、消す。公開の前に止まった run は印を置かないので、公開中の `index.html` が指すファイルに印は付かない
10. 今の commit を `deployed-commit` に書く

- 手順6と手順9は、バケットの一覧を取れなかったときは、印を変えずに止まります。
- 失敗したときは、Actions の画面で deploy-stg を develop で動かします（Run workflow）。手で動かすと、差分を見ずに develop の最新の commit を配置します。失敗した run を動かし直すと、その run の commit を配置するので、後に新しい commit を配置し終えていると、画面とイメージが古い commit に戻ります。
- 5〜9の途中で止まると、S3 は新しい版になりかけで、`deployed-commit` は `deploying` のままです。次の run は、`frontend/` の差分がなくても配置します。`deploying` を書かずに前の commit を残すと、`frontend/` を前の commit と同じ中身に戻した push で、差分なしとして配置を省き、S3 に途中の版が残ります。
- 最初は、Terraform の apply でバケット、ディストリビューション、Parameter Store の値、ロールの権限を作ってから、Actions の画面で deploy-stg を develop で動かします（Run workflow）。apply の前にマージのときに動いた run は、Parameter Store の値がないので失敗します。
- 画面の型検査、lint、テストは PR の CI（ci.yml の `frontend`）で通しているので、デプロイではビルドだけをします。

## 8. prd へのデプロイ

main への push で `.github/workflows/deploy-prd.yml` が動きます。対象は `backend/`、`frontend/`、このワークフロー、`.github/actions/`、`.github/scripts/` が変わったときです。Actions の画面から main で手で動かすこともできます（Run workflow）。

prd には、stg で DB への接続を確かめたイメージを、同じダイジェストのまま出します。main からイメージを作り直しません。stg で動作を確かめたものと同じものを本番に出すためです。

### 承認

AWS に触れる手順は、GitHub の Environment `prd` を付けた1つのジョブ（`deploy`）にまとめます。Environment の保護のルールで人が承認するまで、このジョブは始まらず、AWS のロールも引き受けません。承認は run ごとに1回です。配置するものがあるかは、承認の後に prd のロールで ECS と Parameter Store を読んで決めるので、配置するものがない run（`.github/scripts/` だけを変えた push など）も承認を求めます。承認すると、バックエンドと画面の配置を省いて成功で終わります。

| ジョブ | 承認 | AWS のロール | すること |
|---|---|---|---|
| `frontend-build` | 待たない | 引き受けない | 画面をビルドし、`dist/` を成果物として渡す。メンテナンスのページの時間帯 `VITE_SERVICE_HOURS` は「毎日 12:00〜翌 3:00」 |
| `deploy` | 待つ | stg の `github-image-source-stg`、prd の `github-deploy-prd` の順 | 下の流れ |

Environment `prd` は、GitHub のリポジトリの Settings の Environments で作ります。

| 設定 | 値 |
|---|---|
| Required reviewers | 承認する人 |
| Deployment branches and tags | `main` だけ |
| Environment secrets | `AWS_IMAGE_SOURCE_ROLE_ARN_STG`（infra/stg の output `role_arn_github_image_source`）、`AWS_DEPLOY_ROLE_ARN_PRD`（infra/prd の output `role_arn_github_deploy`） |

ロールの ARN を Environment の Secrets に置くと、承認された `deploy` のジョブだけが読めます。

### 流れ

0. stg のロールで、stg の `/realtime-chat/stg/backend/verified-image-tag` を読む。値は deploy-stg が DB への接続を確かめた後に書く、commit の SHA の先頭12文字。次をすべて満たせば、そのイメージを使う
   - タグの commit が、main の今の commit に含まれる（`git merge-base --is-ancestor`）
   - タグの commit から main の今の commit までに、イメージに入るファイル（Dockerfile が COPY するもの）が変わっていない
   - stg の ECR で、タグ `<タグ>` と `deployed-<タグ>` が同じダイジェストを指す。`deployed-<タグ>` は、deploy-stg が DB への接続を確かめた後にだけ付く。verified-image-tag はタグの名前しか持たないので、確かめたイメージが ECR から消えた後に同じタグで別のイメージが push されても、確かめていないイメージを写さないようにする。写すときは、タグではなくこのダイジェストで指す
1. prd のロールに切り替え、サービスが動かしているイメージのタグの commit から、動かす手順を決める（deploy-stg の「変更がない手順を省くとき」と同じ。比べるファイルは `backend/ecspresso/*/prd/`）。デプロイするのに手順0の条件を満たさないときは、何も変えずに失敗で終える
2. prd の RDS が `available` でなければ、何も変えずに失敗で終える。prd を止めている時間帯（3:00〜12:00）は、12:00 に API のタスク数が戻った後か、`make aws-up ENV=prd` で起動して RDS が `available` になった後に、deploy-prd を main で動かす。11:30 のスケジュールは RDS と NAT だけを起動するので、11:30〜12:00 には動かさない（下の注意）
3. stg の ECR のイメージを、同じタグのまま prd の ECR に写す（下の「イメージの写し方」）
4. タグを `/realtime-chat/prd/backend/image-tag` に書き、マイグレーション、サービスの更新、DB への接続の確認、`verified-image-tag` の書き込み、`deployed-` のタグの追加を行う。deploy-stg の手順2〜6と同じ（`.github/actions/backend-deploy`）。サービスの更新か DB への接続の確認に失敗したら、サービスを `/realtime-chat/prd/backend/verified-task-definition` のタスク定義に戻し、`image-tag` を書き戻す。値がないときは戻さない
5. `/realtime-chat/prd/frontend/deployed-commit` から `frontend/` かこのワークフローが変わっていれば、画面を S3 に置き、CloudFront のキャッシュを消す。「7. フロントエンドのデプロイ」の手順4〜10と同じ

- 画面は、バックエンドの手順が成功した後にだけ置きます。
- 手順0の条件を満たさないのは、develop の新しい commit を stg にだけ配置した後に、それより前の develop を main にマージしたときや、main にマージした直後で deploy-stg がまだ終わっていないときです。前者は develop をもう一度 main にマージし、後者は deploy-stg が終わってから、deploy-prd を main で動かします。
- 3:00 の停止の少し前や、11:30〜12:00（RDS と NAT は起動したが、API のタスク数はまだ 0）に動かさないでください。手順2は動かし始めたときの RDS の状態しか見ないので、配置の途中で RDS や NAT が止まったり、3:00 にタスク数を 0 にした後で、配置がタスク数を 2 に戻したりします。止まったときは、12:00 より後に deploy-prd を main で動かし直します。
- 最初の配置では、手順4でサービスを作るので、DB への接続の確認に失敗しても戻す先がありません。サービスは動いたままで、画面はまだ置かれていないので、利用者は API を使えません。原因を直してから動かし直します。
- `backend/ecspresso/api/prd/` を変えると、deploy-stg のイメージに入るファイル（`backend/ecspresso/api`）も変わるので、stg で新しいタグのイメージが確かめられます。prd はそのタグのイメージを写してデプロイします。

### イメージの写し方

`skopeo copy --preserve-digests` で、stg の ECR から prd の ECR に写します。skopeo は GitHub のランナー（ubuntu-24.04）に入っています。

- `--preserve-digests` は、圧縮のし直しなどでダイジェストが変わる写し方になるときに失敗します。
- 写した後に、prd の ECR のイメージのダイジェストを読み、stg のダイジェストと比べます。2つのダイジェストは run のログに出ます。
- prd の ECR に同じタグのイメージがあれば（動かし直したとき）、写さずにダイジェストだけを比べます。

### stg のイメージを読む方法

stg と prd は別の AWS アカウントです。prd のジョブは、stg のアカウントのロール `github-image-source-stg` を GitHub Actions の OIDC で引き受けて、stg のタグとイメージを読みます。

| 読み方 | 採らなかった理由 |
|---|---|
| stg の ECR のリポジトリポリシーで、prd のデプロイ用のロールに読み取りを許す | Parameter Store の値は、リソースポリシーで別のアカウントに見せられない（RAM で共有できるのは高度な階層のパラメーターだけ）。タグを読むために、結局 stg のロールが要る |
| prd のデプロイ用のロールから、stg のロールを引き受ける（ロールの連鎖） | stg の信頼ポリシーと ECR のポリシーに、prd のアカウント ID を書くことになる。公開リポジトリなので、変数で渡す仕組みも要る |
| **stg のロールを、GitHub Actions の OIDC で直接引き受ける（採用）** | アカウント ID をどこにも書かない。ロールの ARN は Environment の Secrets に置く |

| 項目 | `github-image-source-stg` |
|---|---|
| 引き受けられるジョブ | `repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:environment:prd`（完全一致）。Environment `prd` を付けたジョブだけ |
| ECR | ログインと、`rc-backend-stg` と添付の処理の関数の `rc-<フォルダ名>-stg` のイメージの読み取り（リポジトリの URL、イメージのダイジェスト、イメージの取得）。書き込みはできない |
| Parameter Store | `/realtime-chat/stg/backend/verified-image-tag` の読み取り |
| Lambda | 添付の処理の関数 `rc-<フォルダ名>-stg` の `lambda:GetFunction`（動かしているイメージを読む） |

### prd のデプロイ用のロール

`github-deploy-prd` の権限は、stg の `github-deploy-stg`（「4. デプロイ用のロール」）と同じで、対象が prd のリソースです。違いは、引き受けられるジョブです。

| 項目 | `github-deploy-prd` |
|---|---|
| 引き受けられるジョブ | `repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:environment:prd`（完全一致）。ジョブに Environment を付けると、`sub` の最後はブランチではなく Environment の名前になる。main だけから動かすことは、Environment の保護のルールで決める |
| ECR | ログインと、`rc-backend-prd` と添付の処理の関数の `rc-<フォルダ名>-prd` への push（イメージを写す）、`deployed-` のタグの追加 |
| Lambda | 添付の処理の関数 `rc-<フォルダ名>-prd` の `lambda:UpdateFunctionCode` と `lambda:GetFunction` |

ECR の push の権限があるので、このロールは prd の ECR に、stg を通らないイメージも push できます。このロールを引き受けられるのは、承認された `deploy` のジョブだけです。

### 最初のデプロイ

1. Terraform の変更を develop にマージし、stg に手元から apply する（`github-image-source-stg` ができる）
2. GitHub の Environment `prd` を作り、Required reviewers と Deployment branches を設定する。main にマージする前に作る。ワークフローが参照した Environment がないと、GitHub は保護のルールのない Environment を作り、承認なしでジョブを動かす
3. develop から main への PR をマージし、prd に手元から apply する（`github-deploy-prd` ができる）。main へのマージで動いた run は、承認しても、Environment の Secrets がないので AWS に入れずに失敗する
4. output の2つのロールの ARN を、Environment `prd` の Secrets に入れる
5. Actions の画面で deploy-prd を main で動かし（Run workflow）、承認する
6. ターゲットグループのターゲットが2つ healthy で、1a と 1c に分かれていることを確かめる

### 添付の処理の Lambda の関数

`.github/workflows/deploy-step-functions-prd.yml` は、main への push で `backend/ops/step-functions/` かこのワークフローが変わったときに動き、stg の添付の処理の関数（`rc-<フォルダ名>-stg`）が動かしているイメージを、同じダイジェストのまま prd の ECR（`rc-<フォルダ名>-prd`）に写して、prd の関数（`rc-<フォルダ名>-prd`）を更新します。prd でイメージを作り直しません。ジョブは deploy-prd と同じ Environment `prd` を付けた1つで、承認は run ごとに1回です。ロールも deploy-prd と同じものを使います。

stg の関数のイメージのタグは、deploy-step-functions-stg が付ける `deployed-<commit の SHA の先頭12文字>` です。関数ごとに、次をすべて満たせば写します。

- stg の関数のイメージのタグが `deployed-` で始まる
- タグの commit が、main の今の commit に含まれる
- タグの commit から main の今の commit までに、関数のフォルダ（`backend/ops/step-functions/<フォルダ名>`）が変わっていない

満たさない関数は写さず、ほかの関数を写した後に、理由を出して失敗で終えます。写す元は、stg の関数の `ResolvedImageUri`（ダイジェスト）で指します。写し方は「イメージの写し方」と同じで、prd の ECR には同じタグ `deployed-<SHA>` で置きます。

prd の関数は Terraform（infra/prd の `module.lambda`）が作り、作るときは ECR にあるいちばん新しいイメージを使います。そのため、最初は次の順で置きます。関数がまだないときは、このワークフローはイメージを写すだけにします。

1. ECR のリポジトリと、2つのロールの権限を prd と stg に apply する
2. deploy-step-functions-prd を main で動かし、prd の ECR にイメージを写す
3. Lambda の関数、ステートマシンなどを prd に apply する
