# アプリのデプロイ

作成日：2026-12-05

バックエンド（Django）をECSに、フロントエンドをS3とCloudFrontにデプロイする仕組みです。フロントエンドは「7. フロントエンドのデプロイ」に、prdへのデプロイは「8. prdへのデプロイ」にあります。Terraformのplanとapplyは[TerraformのCI/CD](terraform.md)にあります。

## 1. Terraformとecspressoの分担

| 管理するもの | 道具 | 場所 |
|---|---|---|
| ECSのタスク定義とサービス | [ecspresso](https://github.com/kayac/ecspresso) | `backend/ecspresso/<タスク>/<env>/` |
| Lambdaの関数のイメージと設定、版、別名`current` | [lambroll](https://github.com/fujiwara/lambroll) | `backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json` |
| それ以外のAWSのリソース | Terraform | `infra/modules/aws/`の、AWSのコンソールのサービスごとのモジュール（下の表） |

| モジュール | 作るもの |
|---|---|
| `ecr`（中身は`ecr_unit`） | ECRのリポジトリとライフサイクルポリシー。リポジトリ1つ分の設定を`ecr_unit`にまとめ、`ecr`がアプリごとに呼ぶ。残し方は下の「ECRのイメージの残し方」 |
| `alb` | 内部向けのALB、ターゲットグループ、リスナー |
| `ecs` | ECSのクラスター（キャパシティプロバイダー、ECS Execのログ、Container Insights） |
| `security_group` | ALB、APIのタスク、マイグレーションのタスク、RDS、ElastiCache（`elasticache_enabled`がtrueの環境だけ）のSG |
| `elasticache` | WebSocketの配信（channel layer）に使うElastiCache Serverless（Valkey）。stgとprdに置く |
| `iam_role` | タスクの実行ロール（API用とマイグレーション用）、APIのタスクロール（ECS Execと、DBへのIAM認証の接続）、デプロイ用のロール |
| `cloudwatch_log_group` | タスクのロググループ |
| `secrets_manager` | Djangoの`SECRET_KEY`と、Cognitoのアプリのクライアントシークレットのシークレット |
| `cognito` | Cognitoのユーザープール、マネージドログインのドメインとそのAレコード、Django用のアプリのクライアントと見た目のスタイル |
| `parameter_store` | ecspressoが読む値（`/realtime-chat/<env>/ecspresso/*`）と、lambrollが読む値（`/realtime-chat/<env>/lambroll/*`）と、フロントエンドのデプロイが読む値（`/realtime-chat/<env>/frontend/*`） |
| `s3` | フロントエンドのバケット（パブリックアクセスをすべてブロックし、CloudFrontのOACからだけ読ませる） |
| `cloudfront` | 画面とAPIを1つのドメインで配信するディストリビューション、OAC、ALBへのVPCオリジン、画面のURLに`index.html`を返すCloudFront Functions。`websocket_enabled`がtrueの環境では`/ws/*`の経路も作る |
| `wafv2` | CloudFrontに付けるWAFのWeb ACL（us-east-1）と、そのログのロググループ |

- タスク定義には、デプロイのたびに変わるイメージのタグが入ります。タスク定義をecspressoに任せるので、イメージのタグをTerraformのコードに書かずに済み、Terraformのplanがタグを戻そうとすることもありません。
- ecspressoの定義は環境ごとの値をTerraformが置いたParameter Storeから`{{ ssm }}`で読みます。リポジトリにはアカウントIDやリソースのIDを書きません。lambrollの`function.json`も同じです。
- Lambdaの関数はTerraform（`infra/modules/aws/lambda`）も作ります。`function.json`の設定は、Terraformの設定と同じ値にします。

| Parameter Storeの名前 | 中身 | 書くもの |
|---|---|---|
| `/realtime-chat/<env>/ecspresso/*` | サブネット、SG、ターゲットグループ、ロール、DBの接続先、シークレットのARN、Cognitoの発行者のURLとマネージドログインのURLとクライアントのID、channel layerの接続先 | Terraform（`infra/modules/aws/parameter_store`） |
| `/realtime-chat/<env>/lambroll/*` | Lambdaの関数の実行ロール、添付のバケットの名前、APIのURL、シークレットのARN、サブネットとSG（JSONの配列の文字列） | Terraform（`infra/modules/aws/parameter_store`） |
| `/realtime-chat/<env>/backend/image-tag` | デプロイするイメージのタグ（commitのSHAの先頭12文字） | デプロイのワークフロー、または`make update-image-tag` |
| `/realtime-chat/<env>/backend/verified-image-tag` | DBへの接続を確かめ終えたイメージのタグ。deploy-prdはstgのこの値のイメージを写す | デプロイのワークフロー（「3. 流れ」の手順5） |
| `/realtime-chat/<env>/backend/verified-task-definition` | DBへの接続を確かめ終えたタスク定義のARN（リビジョンまで）。サービスの更新かDBの確認に失敗したときの戻す先と、手順を省くかの判定に使う | デプロイのワークフロー（「3. 流れ」の手順5） |

### ECRのイメージの残し方

ECRのライフサイクルポリシーは、タグ、pushの日時、数でイメージを選んで消します。ECSで動いているかどうかは見ません。そこでデプロイが成功したイメージに`deployed-<タグ>`のタグを足し、ほかのイメージとは別に数を決めて残します。

| 優先度 | 対象 | 残す数（stg） |
|---|---|---|
| 1 | `deployed-`のタグのイメージ | 新しいほうから5個 |
| 2 | すべてのイメージ（`deployed-`のタグのものと、タグのないものを含む） | 新しいほうから5個。6個目より古いものを消す。ただし`deployed-`のタグのイメージは消さない |

- `deployed-`のタグのイメージは優先度2のルールでは消えません。デプロイに失敗したpushが続いても、前にデプロイしたイメージは残ります。
- 優先度2のルールは`deployed-`のタグのイメージも数に入れます。新しいほうの5個がデプロイしたイメージなら、タグが`deployed-`でないイメージはすべて消えます。デプロイしていないイメージを決まった数だけ残す仕組みではありません。
- 数はpushした日時の新しい順に数えます。後からタグを足してもpushの日時は変わりません。
- 前の版に戻すときは、戻す変更をrevertするcommitをdevelopに入れ、新しいイメージとしてデプロイします。古いcommitのrunを動かし直して戻すと、そのイメージはpushの日時が古いので、後のデプロイで数から押し出されて消えます。動いているイメージが消えると、タスクを入れ替えるときにイメージを取得できません。

## 2. ecspressoの定義

ecspressoの定義はデプロイするイメージを作るアプリのフォルダ（`backend/`）に置きます。タスク定義のコマンド、ポート、環境変数はアプリのコードに合わせて変わるので、コードと一緒に変更して確かめます。フロントエンドはS3とCloudFrontで配信し、ECSを使わないので、ecspressoの定義はありません。

名前の付け方：ECRのリポジトリ（`rc-backend-<env>`）とイメージのタグは、`backend/`から作るイメージ1つに付けます。ECSのサービス、タスク定義、SG、タスクロール、ロググループ、ターゲットグループは、そのイメージで動かすタスクごとに`rc-api-<env>`、`rc-db-migrator-<env>`のように名前を付けます。`backend/`から動かすタスクが増えたら、タスクごとにフォルダと名前を足します。

| フォルダ | 使い方 | 中身 |
|---|---|---|
| `backend/ecspresso/api/stg/` | `ecspresso deploy` | APIのサービス`rc-api-stg`。stgはFARGATE_SPOT、タスク数1、ECS Execを有効にする。FARGATE_SPOTはタスクを止める2分前にSIGTERMを送るので、コンテナの`stopTimeout`を上限の120秒にして、処理中のリクエストを終える時間を取る |
| `backend/ecspresso/db-migrator/stg/` | `ecspresso run` | タスク定義`rc-db-migrator-stg`。`python manage.py migrate`と`python manage.py grant_app_db_user`を1回だけのタスクとして動かす。中断されないようFARGATEで動かす |
| `backend/ecspresso/api/prd/` | `ecspresso deploy` | APIのサービス`rc-api-prd`。stgとの違いは、FARGATE（Spotを使わない）、タスク数2、ホスト名（`horohoro-dev-rc.com`）、Parameter Storeのパス（`/realtime-chat/prd/`）。FargateのサービスはタスクをAZに散らして置くので、2つのタスクは1aと1cのプライベートサブネットに分かれる |
| `backend/ecspresso/db-migrator/prd/` | `ecspresso run` | タスク定義`rc-db-migrator-prd`。stgと同じ形で、値を`/realtime-chat/prd/`から読む |

APIとマイグレーションのタスクは同じイメージを使います。Djangoの`SECRET_KEY`はTerraformが作ったSecrets Managerのシークレットから入れます。

APIのタスクには、Cognitoのログインの設定も入れます（マイグレーションのタスクには入れません）。

| 環境変数 | 値の出どころ |
|---|---|
| `APP_ORIGIN` | タスク定義に書く（`https://stg.horohoro-dev-rc.com`）。ログインのコールバックとログアウトの戻り先のURLを組み立てる |
| `COGNITO_ISSUER`、`COGNITO_DOMAIN_URL`、`COGNITO_CLIENT_ID` | Parameter Storeの`cognito-issuer`、`cognito-domain-url`、`cognito-client-id` |
| `COGNITO_CLIENT_SECRET` | Secrets Managerの`realtime-chat/<env>/backend/cognito-client-secret`。ARNはParameter Storeの`cognito-client-secret-arn`。読めるのはAPIの実行ロールだけ |

- クライアントシークレットの値はCognitoが作り、Terraformは`aws_cognito_user_pool_client`の属性として受け取ってSecrets Managerに入れます。そのため値はTerraformのstateにも残ります。
- Cognitoの値を足したときは、Terraformのapplyを先に済ませてからAPIをデプロイします（下の「流れ」の最後の項目）。

APIのタスクには、WebSocketの配信に使うValkeyの接続先も入れます。

| 環境変数 | 値の出どころ |
|---|---|
| `CHANNEL_LAYER_URL` | Parameter Storeの`channel-layer-url`。TerraformがElastiCache Serverlessの接続先から`rediss://<ホスト>:<ポート>`を作って置く |

- ServerlessはパスワードやIAMの認証を使わずに受けます。SGでAPIのタスクからだけ受けるので、タスクロールにElastiCacheの権限は要りません。デプロイ用のロールは`/realtime-chat/<env>/ecspresso/*`を接頭辞で読めるので、パラメーターを足してもロールは変えません。
- `channel-layer-url`を足したときは、Terraformのapplyを先に済ませてからAPIをデプロイします（下の「流れ」の最後の項目）。

DBにはタスクごとに別の利用者で接続します。

| タスク | DBの利用者 | 認証 | 権限 |
|---|---|---|---|
| マイグレーション | RDSのマスター | パスワード。RDSが管理するマスターのシークレットのJSONのキー（`username`、`password`）から、ECSが環境変数`DB_USER`、`DB_PASSWORD`に入れる。このシークレットを読めるのは、マイグレーションの実行ロール（`rc-db-migrator-task-execution-<env>`）だけ | テーブルの所有者 |
| API | アプリ用の利用者（stgは`rc_app`。名前は`infra/<env>/variables.tf`の`rds.app_username`） | RDSのIAM認証。接続するたびに、タスクロールの権限（`rds-db:connect`）で15分有効のトークンを作る。パスワードはない | `public`スキーマのテーブルの読み書き。テーブルの作成、変更、削除はできない |

- RDSが管理するマスターのパスワードはRDSが7日ごとに変えます。ECSがシークレットを環境変数に入れるのはタスクの起動のときだけなので、長く動くAPIのタスクがマスターのパスワードで接続すると、パスワードが変わった後の新しい接続が失敗します。そのためAPIはIAM認証で接続し、パスワードを持ちません。マイグレーションのタスクはデプロイのたびに起動して数分で終わります。
- アプリ用の利用者はマイグレーションのタスクが`grant_app_db_user`で作り、権限を付けます。何度動かしてもかまいません。利用者の名前はParameter Storeの`db-app-user`から環境変数`DB_APP_USER`に入れます。
- APIは環境変数`DB_IAM_AUTH=true`のとき、`apps.database.backends.iam_postgresql`のDBバックエンドで接続します（`backend/config/settings/deployed.py`）。

## 3. 流れ

developへのpushで`.github/workflows/deploy-stg.yml`が動きます。対象は`backend/`（ecspressoの定義を含む）、`frontend/`、このワークフロー、`.github/actions/`、`.github/scripts/`が変わったときです。Actionsの画面から手で動かすこともできます（developを選んだときだけ）。

deploy-stgとdeploy-prdに共通の手順はcomposite actionとスクリプトにあります。イメージの用意（stgはビルド、prdはstgから写す）とロールの引き受けは、それぞれのワークフローに書きます。引き受けるロールと回数が環境ごとに違うためです。

| 場所 | 中身 |
|---|---|
| `.github/actions/backend-plan` | 動かす手順を決める（同じフォルダの`plan.sh`、下の「変更がない手順を省くとき」）。デプロイするときは、RDSが`available`かを確かめる（手順0） |
| `.github/actions/backend-deploy` | 手順2〜6 |
| `.github/actions/frontend-plan` | 画面を配置するかを決める（同じフォルダの`plan.sh`、「7. フロントエンドのデプロイ」の手順1） |
| `.github/actions/frontend-publish` | 画面をS3に置き、CloudFrontのキャッシュを消す（「7. フロントエンドのデプロイ」の手順3〜10） |
| `.github/actions/setup-ecspresso` | 版とチェックサムを固定したecspressoを入れる |
| `.github/scripts/get-optional-parameter.sh` | Parameter Storeの値を読む。パラメーターがないときは空にする |

環境ごとの値（クラスター、サービス、Parameter Storeの名前、ecspressoの設定のファイル）は、ワークフローがactionのinputsで渡します。ecspressoの版とチェックサムは`setup-ecspresso`にあります。

`backend`（下の1〜6）と、画面の`frontend`、`frontend-build`、`frontend-publish`（「7. フロントエンドのデプロイ」）のジョブが、毎回この順に動きます。画面のジョブは`backend`が成功したときだけ動くので、新しい画面がまだ配置されていないAPIを呼ぶことはありません。`backend`が失敗したときは画面も前の版のままです。どちらのジョブも前に配置し終えたcommitと今のcommitの差分を見て、変わっていなければ配置を省きます。

| ジョブ | 前に配置し終えたcommitの置き場所 |
|---|---|
| `backend` | サービスが動かしているイメージのタグ（commitのSHAの先頭12文字） |
| `frontend` | Parameter Storeの`/realtime-chat/<env>/frontend/deployed-commit`（ワークフローが配置の後に書く） |

pushの前のcommit（`github.event.before`）との差分では決めません。デプロイのrunは1つずつ順に動き、前のrunを待っているrunは後から来たrunに置き換えられます。たとえば`backend/`だけを変えたpushのrunが待っている間に、`frontend/`だけを変えたpushが来ると、前のrunは動きません。後のrunが直前のpushとの差分だけを見ると、`backend/`の変更が配置されずに残ります。配置し終えたcommitと比べれば、置き換えられたrunの変更も配置します。

`backend`のジョブは次のとおりです。手順5でDBへの接続を確かめる理由とジョブ全体の流れの要約は、[ADR-0008](../../adr/0008-deploy-db-check-and-rollback.md)にあります。

0. RDSの状態を見て`available`でなければ、何も変えずに失敗で終える。stgを止めている時間帯（`docs/design/architecture.md`の4.1）はNATも止まっていて、APIのタスクはイメージもシークレットも取れない。起動した後（`make aws-up ENV=stg`か、12:00の起動のスケジュール）に、Actionsの画面でdeploy-stgをdevelopで動かす（Run workflow）
1. イメージをビルドし、commitのSHAの先頭12文字をタグにしてECRにpushする。タグは書き換えられないので、同じcommitのイメージがECRにあればpushしない。ビルドのレイヤーはGitHub Actionsのキャッシュに週ごとに置き、依存が変わらなければ依存を入れる層を作り直さない。週が変わると全部の層を作り直し、Debianの更新を入れる
2. タグを`/realtime-chat/stg/backend/image-tag`に書く
3. `ecspresso run`でマイグレーションとアプリ用のDBの利用者の権限付与を動かし、終わるのを待つ。失敗したら、ここで止まる
4. `ecspresso deploy`でサービスを新しいタスク定義に更新し、安定するまで待つ。サービスがまだないときは`ecspresso deploy`がサービスを作る。失敗したら（安定を待つ間の時間切れを含む）、手順5と同じようにサービスを戻す
5. サービスが使っているタスク定義で、`python manage.py migrate --check`を1回だけのタスクとして動かす。APIの利用者でDBに接続でき、適用していないマイグレーションがないことを確かめる。ALBのヘルスチェックはDBを使わないので、DBに接続できなくてもサービスは安定する。ここで失敗したら、サービスを`/realtime-chat/stg/backend/verified-task-definition`のタスク定義（前にDBへの接続を確かめ終えたもの）に戻し、`image-tag`をそのタスク定義のイメージのタグに書き戻し、安定するまで待ってから、ワークフローを失敗で終える。値がないとき（サービスを作ったばかりのときや、パラメーターを消したとき）は戻さない。成功したら、タグを`/realtime-chat/stg/backend/verified-image-tag`に、確かめたタスク定義のARNを`verified-task-definition`に書く
6. サービスが動かしているイメージに`deployed-<タグ>`のタグを足す。同じイメージにタグを足すだけで、pushし直さない（「ECRのイメージの残し方」）

pushで動いたときは、変更のない手順を省きます（下の「変更がない手順を省くとき」）。

- デプロイは同時に1つだけ動きます。後から来たものは前のものが終わるのを待ちます。待っているrunは1つだけで、さらに後から来たrunに置き換えられます。
- ECSのサービスとタスク定義を変えるのはこのワークフローだけです。Terraformはサービスを持たず、停止と起動のスケジュールはタスクの数だけを変えます。コンソールや手元からサービスを更新しない運用なので、ワークフローの外での変更は検知しません。
- サービスはデプロイのサーキットブレーカーを有効にしているので、新しいタスクが起動しないときは直前のデプロイのタスク定義に戻ります。そのタスク定義はDBへの接続を確かめたものとは限りません。手順4が失敗で終わったときはワークフローが`verified-task-definition`に戻し直します。タスクが起動してDBに接続できないときはサーキットブレーカーでは戻らないので、手順5でワークフローが戻します。
- ジョブの`timeout-minutes`を超えて止められたときは戻す手順も動きません。次のrunがサービスのタスク定義と`verified-task-definition`の違いに気づいて、すべての手順を動かします（「変更がない手順を省くとき」）。
- 手順5で戻した後も、DBは手順3のマイグレーションを適用した状態のままです。
- 手順5の戻す処理はRun workflowで`fail_db_check`を選ぶと試せます。先に`fail_db_check`を選ばずに一度成功させ、`verified-task-definition`にARNが入っていることを確かめてから試します。値がないと戻しません。DBへの接続の確認を終了コード1で終わるコマンドに差し替えます。サービスは新しいタスク定義に更新された後、`verified-task-definition`のタスク定義に戻り、runは失敗で終わります。Run workflowのボタンはワークフローが既定のブランチ（main）にあるときだけ画面に出ます。ないときは`gh workflow run deploy-stg.yml --ref develop -f fail_db_check=true`で動かします。
- マイグレーションが成功してサービスの更新が失敗したときは、DBだけが新しい状態になります。マイグレーションは前の版のアプリでも動くように書きます。
- タスク定義が新しいParameter Storeの値やロールの権限を使うときは、Terraformのapplyを先に済ませます。値がないと、`ecspresso run`がタスク定義を作れずに止まります。applyの後にActionsの画面でdeploy-stgをdevelopで動かします（Run workflow）。失敗したrunを動かし直すと、そのrunのcommitをデプロイするので、後に新しいcommitをデプロイし終えていると、古いcommitに戻ります。

### 変更がない手順を省くとき

pushで動いたときは、サービスが今動かしているイメージのタグ（commitのSHAの先頭12文字）のcommitと、今のcommitの差分を見て、動かす手順を決めます。サービスのイメージはマイグレーションが成功した後にしか入れ替わらないので、そのcommitまでのマイグレーションはDBに反映済みです。

| 変わったもの | 動かす手順 |
|---|---|
| イメージに入るファイルも、DBに関わるファイルも変わっていない | 手順6だけ（サービスが動かしているイメージにタグがなければ付ける）。手順0も省くので、stgを止めている間も成功する |
| イメージに入るファイルだけが変わった | 手順3（マイグレーション）を省き、ほかはすべて |
| DBに関わるファイルが変わった | すべて |

イメージに入るファイルはDockerfileがCOPYするものと、APIのサービスとタスク定義です。

| イメージに入るファイル | DBに関わるファイル |
|---|---|
| `backend/Dockerfile`、`backend/.dockerignore` | `backend/apps/*/migrations/`（アプリのマイグレーション） |
| `backend/manage.py` | `backend/apps/database/`（DBの利用者の権限付与のコマンドと、DBバックエンド） |
| `backend/config/` | `backend/config/settings/`（`INSTALLED_APPS`が変わると、動かすマイグレーションが変わる） |
| `backend/apps/` | `backend/pyproject.toml`、`backend/uv.lock`（Djangoなどの更新で、ライブラリのマイグレーションが増えうる） |
| `backend/pyproject.toml`、`backend/uv.lock` | `backend/ecspresso/db-migrator/`（マイグレーションのタスク定義） |
| `backend/ecspresso/api/` | |

- `backend/tests/`、`backend/Makefile`、`backend/README.md`、このワークフロー、文書だけを変えたときは、デプロイを省きます。
- 手で動かしたとき（Run workflow）、サービスがないとき、サービスのイメージのタグのcommitが見つからないときは、すべての手順を動かします。
- サービスのタスク定義のARNが`verified-task-definition`（手順5でDBへの接続を確かめ終えたタスク定義）と違うときも、すべての手順を動かします。手順4でサービスを更新した後、手順5が終わる前にrunが止まると、サービスは確かめていないタスク定義で動いています。このとき差分だけで決めると、次のrunは手順5を省いて成功し、`frontend`のジョブも動きます。値がまだないとき（最初のrun）も、すべての手順を動かします。
- タスク定義のARN（リビジョンまで）で比べるので、同じタグのまま環境変数やロールだけを変えたタスク定義で止まったときも、確かめていないことが分かります。
- サービスのイメージのタグが`verified-image-tag`と違うときも、すべての手順を動かします。手順5はタグとタスク定義を順に書くので、間で止まると2つの値がそろいません。deploy-prdは`verified-image-tag`のイメージを写すので、そろうまで動かし直します。
- 手順4、5で戻す先も、このrunの前にサービスが使っていたタスク定義ではなく、`verified-task-definition`です。前のrunが手順4の後、手順5の前に止まっていても、確かめていないタスク定義に戻りません。`verified-task-definition`を消すと戻す先がなくなるので、消したときは`fail_db_check`を選ばずに一度成功させて記録を作り直します。
- マイグレーションを省いて適用していないマイグレーションが残っていたときは、手順5の`migrate --check`が失敗し、サービスを前のタスク定義に戻します。そのときはRun workflowで動かし直すと、マイグレーションを動かします。
- デプロイを省いたときはParameter Storeの`image-tag`も書き換えません。サービスが動かしているイメージのタグのままです。手順4、5でサービスを戻したときも`image-tag`を戻す先のイメージのタグに書き戻すので、サービスが動かしているイメージのタグと同じになります。書き戻す前にrunが止まると、`image-tag`に確認に失敗したタグが残ります。`image-tag`を読むのはecspressoだけで、デプロイするrunは最初に`image-tag`を書き直すので、デプロイには影響しません。

## 4. デプロイ用のロール

ワークフローはGitHub ActionsのOIDCでロール`github-deploy-<env>`を引き受けます。Terraformの権限は付けず、アプリのデプロイに要る権限だけを付けます。

| 項目 | 内容 |
|---|---|
| 引き受けられるジョブ | stg：`repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:ref:refs/heads/develop`（完全一致）。GitHubのOIDCのトークンの`sub`には名前のあとに数字のIDが付く。IDは`infra/<env>/variables.tf`のlocalsに書く。ジョブに`environment`を付けると`sub`の形が変わり、引き受けられなくなる。prdは「8. prdへのデプロイ」 |
| ECR | ログインと、バックエンドのリポジトリへのpush、デプロイしたイメージへのタグの追加 |
| RDS | stgのDBインスタンスの状態の読み取り（手順0） |
| Parameter Store | イメージのタグ（`image-tag`、`verified-image-tag`）と、確かめ終えたタスク定義（`verified-task-definition`）の読み書きと、`/realtime-chat/<env>/ecspresso/*`の読み取り |
| ECS | タスク定義の登録、stgのクラスターのサービスの作成と更新、更新が終わるまでの待機（サービスのデプロイの読み取り）、マイグレーションと、DBへの接続の確認の1回だけのタスクの実行 |
| IAM | タスクの実行ロール（API用とマイグレーション用）とタスクロールの`iam:PassRole`（`ecs-tasks.amazonaws.com`に渡すときだけ）と、Lambdaの関数の実行ロールの`iam:PassRole`（`lambda.amazonaws.com`に渡すときだけ） |
| Lambda | 関数`rc-<フォルダ名>-<env>`の作成、設定とコードの更新、版の発行と一覧、別名の作成と更新と読み取り、版の削除（版を付けたARNだけで、関数そのものは消せない） |
| EC2 | VPCの中に置く関数の作成と設定の更新で、Lambdaが確かめるサブネット、SG、VPCの読み取り |
| Parameter Store（Lambda） | `/realtime-chat/<env>/lambroll/*`の読み取り |
| CloudWatch Logs | 1回だけのタスクのログの読み取り |
| S3 | フロントエンドのバケットの一覧、オブジェクトの書き込みと削除。ほかのバケットには触れない |
| CloudFront | stgのディストリビューションのキャッシュの削除と、削除の状態の読み取り |
| Parameter Store（フロントエンド） | `/realtime-chat/<env>/frontend/*`の読み取り（バケットの名前、ディストリビューションのID、配置し終えたcommit）と、`deployed-commit`の書き込み |

デプロイ用のロールはマイグレーションの実行ロールを渡せるので、マスターのシークレットを環境変数に入れるタスクを動かせます。デプロイ用のロールを引き受けられるのはdevelopブランチのジョブだけなので、developに入るコードはPRのレビューを通します。

ロールのARNはリポジトリのSecretsの`AWS_DEPLOY_ROLE_ARN_STG`に置きます。値はinfra/stgのoutput `role_arn_github_deploy`です。

## 5. 最初のデプロイ

1. Terraformの変更をdevelopにマージし、stgに手元からapplyする（[Terraformを手元から動かす手順](../../operations/terraform-local.md)）
2. output `role_arn_github_deploy`の値をリポジトリのSecretsの`AWS_DEPLOY_ROLE_ARN_STG`に入れる
3. Actionsの画面でdeploy-stgをdevelopで動かす（Run workflow）。マージのときに動いたrunはSecretsがないので失敗している
4. ターゲットグループのターゲットがhealthyになったことを確かめる

## 6. 手元からの操作

ecspressoの定義の確かめやECS Execでタスクに入るときに使います。手元にecspressoとECS ExecのためのSession Manager pluginが要ります。

AWSの認証は、[Terraformを手元から動かす手順](../../operations/terraform-local.md)の1.3で作るプロファイル`rc-terraform-stg`を使います。`mk/aws.mk`と`scripts/aws_cost_cutter/`は、`AWS_PROFILE`がなければこの名前を使います。IAM Identity Centerのプロファイルなら、先にログインします。`aws-login`は`backend/Makefile`にあります。

```bash
make -C backend aws-login ENV=stg
```

ecspressoは環境変数`AWS_PROFILE`のプロファイルを使います。`make`の中で決めたプロファイルはシェルに残らないので、リポジトリの一番上のフォルダで指定してから動かします。

```bash
export AWS_PROFILE=rc-terraform-stg AWS_REGION=ap-northeast-1
```

```bash
ecspresso diff --config backend/ecspresso/api/stg/ecspresso.yml
```

```bash
ecspresso exec --config backend/ecspresso/api/stg/ecspresso.yml --command "python manage.py check --deploy"
```

## 7. フロントエンドのデプロイ

### 配信の形

画面とAPIを1つのドメイン（stgは`stg.horohoro-dev-rc.com`）のCloudFrontで受けます。画面は同じオリジンの`/api/`を呼ぶので、セッションのCookieとCSRFのトークンがそのまま使えます。

| パス | オリジン | キャッシュ | そのほか |
|---|---|---|---|
| `/api/*` | 内部向けのALBに、VPCオリジンを通してHTTPS（オリジンのドメイン名は`alb.stg.horohoro-dev-rc.com`） | しない | すべてのHTTPメソッド、ヘッダー、Cookie、クエリ文字列を送る。Hostはオリジンの名前にする。応答は書き換えない |
| `/ws/*` | `/api/*`と同じALB | しない | WebSocket。メソッドはGETとHEADだけ。ヘッダー（WebSocketのヘッダーとOriginを含む）、Cookie、クエリ文字列を送り、Hostはオリジンの名前にする。ALBのアイドルタイムアウトは60秒のままで、画面が30秒ごとにpingを送る（[ADR-0007](../../adr/0007-websocket-elasticache-serverless.md)） |
| それ以外 | S3のバケット（OACで読む） | オブジェクトの`Cache-Control`に従う | CloudFront Functionsがパスの最後の部分に`.`がないURL（`/`、`/rooms/1`など）を`/index.html`に書き換える。AWSの管理するセキュリティのヘッダーを付ける |

- httpは受け付けず、httpsだけで受けます。httpで来たリクエストにはCloudFrontが403を返します。証明書はus-east-1のACMのもの（`stg.horohoro-dev-rc.com`と`auth.stg.horohoro-dev-rc.com`）です。
- 画面のURLを`index.html`にする処理はS3の振る舞いにだけ付けたCloudFront Functionsで行います。ディストリビューションのエラーページの設定は`/api/*`の応答にも効くので使いません。
- HostをALBの名前にするので、Djangoの`ALLOWED_HOSTS`は`alb.stg.horohoro-dev-rc.com`です。ブラウザが送るOriginは`https://stg.horohoro-dev-rc.com`なので、`CSRF_TRUSTED_ORIGINS`に入れます（`backend/ecspresso/api/stg/ecs-task-def.json`）。
- S3のバケットはディストリビューション1つからの`s3:GetObject`だけを許します。オブジェクトのURLに直接つなぐと403になります。一覧を許さないので、ないファイルをCloudFrontから読んだときも403になります。
- ALBは内部向けで、プライベートサブネットに置きます。SGでCloudFrontがVPCオリジンのためにVPCに作るSG（`CloudFront-VPCOrigins-Service-SG`）からのHTTPSだけを受けます。インターネットからALBには届きません（[ADR-0005](../../adr/0005-alb-cloudfront-vpc-origin.md)）。
- ディストリビューションにはWAFのWeb ACLを付けます。ルールは[構成の全体像](../architecture.md)の3.8にあります。

### 流れ

画面のデプロイは3つのジョブで動きます。

| ジョブ | AWSのロール | すること |
|---|---|---|
| `frontend` | 引き受ける | 下の1。gitとawsコマンドだけを動かす |
| `frontend-build` | 引き受けない | 下の2。依存のパッケージを入れてビルドし、`dist/`を成果物（artifact）として渡す |
| `frontend-publish` | 引き受ける | 下の3〜10。リポジトリのスクリプトとawsコマンドだけを動かす |

依存のパッケージ（pnpm installで入るコード）は、ロールの認証情報があるジョブでは動きません。乗っ取られたパッケージがビルドに入っても、デプロイ用のロールの権限は使えません。ただしそのパッケージが作った画面のファイルはS3に置かれます。

1. Parameter Storeの`/realtime-chat/stg/frontend/deployed-commit`から前に配置し終えたcommitを読み、今のcommitとの`frontend/`とワークフローのファイルの差分を見る。ワークフローはビルドに渡すメンテナンスのページの時間帯（`VITE_SERVICE_HOURS`）を持つ。差分がなければ、2〜10を省いて終わる。手で動かしたとき、値がないとき、値が`deploying`のとき、そのcommitが見つからないときは、配置する
2. `pnpm run build`（型検査とvite build）で`frontend/dist/`を作る
3. Parameter Storeの`/realtime-chat/stg/frontend/bucket-name`と`cloudfront-distribution-id`から配置先を読む
4. `deployed-commit`に`deploying`を書く
5. `assets/`の下のファイルを置く。名前に中身のハッシュが付くので、`Cache-Control: public, max-age=31536000, immutable`を付ける
6. `dist/assets/`にあるファイルと、もうS3にないファイルの、消す予定の印を消す（`prune-frontend-assets.sh unmark`）。新しい`index.html`を置く手順7より前に消すので、手順7の後にrunが止まっても、公開した`index.html`が指すファイルに古い印は残らない
7. ほかのファイル（`index.html`など）を置く。`Cache-Control: no-cache`を付け、ブラウザに毎回確かめさせる。CloudFrontはキャッシュのポリシー（Managed-CachingOptimized）の最小のTTLの1秒だけキャッシュする。その後`assets/`と`_deploy/`の外で`dist/`にないファイルを消す。`_deploy/`の印は手順6と手順9で扱う
8. CloudFrontの`/index.html`のキャッシュを消し、終わるまで待つ。画面のURLはCloudFront Functionsが`/index.html`に書き換えてからキャッシュを引くので、このパスだけを消せば足りる
9. `assets/`で`dist/assets/`にないファイルを7日おいてから消す（`prune-frontend-assets.sh retire`）。古い`index.html`を開いたままの画面は、その`index.html`が指すファイルを後から読むため
   - 初めて見つけたときに`_deploy/superseded/assets/<名前>`に空の印を置き、印のLastModifiedから7日たった後のデプロイで、ファイルと印を消す。ファイルのLastModifiedはアップロードの時刻で、`dist/`からなくなった時刻ではないので使わない
   - 新しい`index.html`を公開した後にだけ印を置き、消す。公開の前に止まったrunは印を置かないので、公開中の`index.html`が指すファイルに印は付かない
10. 今のcommitを`deployed-commit`に書く

- 手順6と手順9はバケットの一覧を取れなかったときは、印を変えずに止まります。
- 失敗したときは、Actionsの画面でdeploy-stgをdevelopで動かします（Run workflow）。手で動かすと、差分を見ずにdevelopの最新のcommitを配置します。失敗したrunを動かし直すと、そのrunのcommitを配置するので、後に新しいcommitを配置し終えていると、画面とイメージが古いcommitに戻ります。
- 5〜9の途中で止まると、S3は新しい版になりかけで、`deployed-commit`は`deploying`のままです。次のrunは`frontend/`の差分がなくても配置します。`deploying`を書かずに前のcommitを残すと、`frontend/`を前のcommitと同じ中身に戻したpushで、差分なしとして配置を省き、S3に途中の版が残ります。
- 最初はTerraformのapplyでバケット、ディストリビューション、Parameter Storeの値、ロールの権限を作ってから、Actionsの画面でdeploy-stgをdevelopで動かします（Run workflow）。applyの前にマージのときに動いたrunはParameter Storeの値がないので失敗します。
- 画面の型検査、lint、テストはPRのCI（ci.ymlの`frontend`）で通しているので、デプロイではビルドだけをします。

## 8. prdへのデプロイ

mainへのpushで`.github/workflows/deploy-prd.yml`が動きます。対象は`backend/`、`frontend/`、このワークフロー、`.github/actions/`、`.github/scripts/`が変わったときです。Actionsの画面からmainで手で動かすこともできます（Run workflow）。

prdにはstgでDBへの接続を確かめたイメージを同じダイジェストのまま出します。mainからイメージを作り直しません。stgで動作を確かめたものと同じものを本番に出すためです。

### 承認

AWSに触れる手順は、GitHubのEnvironment `prd`を付けた1つのジョブ（`deploy`）にまとめます。Environmentの保護のルールで人が承認するまで、このジョブは始まらず、AWSのロールも引き受けません。承認はrunごとに1回です。配置するものがあるかは承認の後にprdのロールでECSとParameter Storeを読んで決めるので、配置するものがないrun（`.github/scripts/`だけを変えたpushなど）も承認を求めます。承認すると、バックエンドと画面の配置を省いて成功で終わります。

| ジョブ | 承認 | AWSのロール | すること |
|---|---|---|---|
| `frontend-build` | 待たない | 引き受けない | 画面をビルドし、`dist/`を成果物として渡す。メンテナンスのページの時間帯`VITE_SERVICE_HOURS`は「毎日12:00〜翌3:00」 |
| `deploy` | 待つ | stgの`github-image-source-stg`、prdの`github-deploy-prd`の順 | 下の流れ |

Environment `prd`はGitHubのリポジトリのSettingsのEnvironmentsで作ります。

| 設定 | 値 |
|---|---|
| Required reviewers | 承認する人 |
| Deployment branches and tags | `main`だけ |
| Environment secrets | `AWS_IMAGE_SOURCE_ROLE_ARN_STG`（infra/stgのoutput `role_arn_github_image_source`）、`AWS_DEPLOY_ROLE_ARN_PRD`（infra/prdのoutput `role_arn_github_deploy`） |

ロールのARNをEnvironmentのSecretsに置くと、承認された`deploy`のジョブだけが読めます。

### 流れ

0. stgのロールでstgの`/realtime-chat/stg/backend/verified-image-tag`を読む。値はdeploy-stgがDBへの接続を確かめた後に書く、commitのSHAの先頭12文字。次をすべて満たせば、そのイメージを使う
   - タグのcommitがmainの今のcommitに含まれる（`git merge-base --is-ancestor`）
   - タグのcommitからmainの今のcommitまでに、イメージに入るファイル（DockerfileがCOPYするもの）が変わっていない
   - stgのECRでタグ`<タグ>`と`deployed-<タグ>`が同じダイジェストを指す。`deployed-<タグ>`はdeploy-stgがDBへの接続を確かめた後にだけ付く。verified-image-tagはタグの名前しか持たないので、確かめたイメージがECRから消えた後に同じタグで別のイメージがpushされても、確かめていないイメージを写さないようにする。写すときはタグではなくこのダイジェストで指す
1. prdのロールに切り替え、サービスが動かしているイメージのタグのcommitから動かす手順を決める（deploy-stgの「変更がない手順を省くとき」と同じ。比べるファイルは`backend/ecspresso/*/prd/`）。デプロイするのに手順0の条件を満たさないときは、何も変えずに失敗で終える
2. prdのRDSが`available`でなければ、何も変えずに失敗で終える。prdを止めている時間帯（3:00〜12:00）は12:00にAPIのタスク数が戻った後か、`make aws-up ENV=prd`で起動してRDSが`available`になった後にdeploy-prdをmainで動かす。11:30のスケジュールはRDSとNATだけを起動するので、11:30〜12:00には動かさない（下の注意）
3. stgのECRのイメージを、同じタグのままprdのECRに写す（下の「イメージの写し方」）
4. タグを`/realtime-chat/prd/backend/image-tag`に書き、マイグレーション、サービスの更新、DBへの接続の確認、`verified-image-tag`の書き込み、`deployed-`のタグの追加を行う。deploy-stgの手順2〜6と同じ（`.github/actions/backend-deploy`）。サービスの更新かDBへの接続の確認に失敗したら、サービスを`/realtime-chat/prd/backend/verified-task-definition`のタスク定義に戻し、`image-tag`を書き戻す。値がないときは戻さない
5. `/realtime-chat/prd/frontend/deployed-commit`から`frontend/`かこのワークフローが変わっていれば、画面をS3に置き、CloudFrontのキャッシュを消す。「7. フロントエンドのデプロイ」の手順4〜10と同じ

- 画面はバックエンドの手順が成功した後にだけ置きます。
- 手順0の条件を満たさないのは、developの新しいcommitをstgにだけ配置した後に、それより前のdevelopをmainにマージしたときや、mainにマージした直後でdeploy-stgがまだ終わっていないときです。前者はdevelopをもう一度mainにマージし、後者はdeploy-stgが終わってから、deploy-prdをmainで動かします。
- 3:00の停止の少し前や、11:30〜12:00（RDSとNATは起動したが、APIのタスク数はまだ0）に動かさないでください。手順2は動かし始めたときのRDSの状態しか見ないので、配置の途中でRDSやNATが止まったり、3:00にタスク数を0にした後で、配置がタスク数を2に戻したりします。止まったときは12:00より後にdeploy-prdをmainで動かし直します。
- 最初の配置では手順4でサービスを作るので、DBへの接続の確認に失敗しても戻す先がありません。サービスは動いたままで、画面はまだ置かれていないので、利用者はAPIを使えません。原因を直してから動かし直します。
- `backend/ecspresso/api/prd/`を変えると、deploy-stgのイメージに入るファイル（`backend/ecspresso/api`）も変わるので、stgで新しいタグのイメージが確かめられます。prdはそのタグのイメージを写してデプロイします。

### イメージの写し方

`skopeo copy --preserve-digests`でstgのECRからprdのECRに写します。skopeoはGitHubのランナー（ubuntu-24.04）に入っています。

- `--preserve-digests`は圧縮のし直しなどでダイジェストが変わる写し方になるときに失敗します。
- 写した後にprdのECRのイメージのダイジェストを読み、stgのダイジェストと比べます。2つのダイジェストはrunのログに出ます。
- prdのECRに同じタグのイメージがあれば（動かし直したとき）、写さずにダイジェストだけを比べます。

### stgのイメージを読む方法

stgとprdは別のAWSアカウントです。prdのジョブはstgのアカウントのロール`github-image-source-stg`をGitHub ActionsのOIDCで引き受けて、stgのタグとイメージを読みます。

| 読み方 | 採らなかった理由 |
|---|---|
| stgのECRのリポジトリポリシーで、prdのデプロイ用のロールに読み取りを許す | Parameter Storeの値は、リソースポリシーで別のアカウントに見せられない（RAMで共有できるのは高度な階層のパラメーターだけ）。タグを読むために、結局stgのロールが要る |
| prdのデプロイ用のロールから、stgのロールを引き受ける（ロールの連鎖） | stgの信頼ポリシーとECRのポリシーに、prdのアカウントIDを書くことになる。公開リポジトリなので、変数で渡す仕組みも要る |
| **stgのロールをGitHub ActionsのOIDCで直接引き受ける（採用）** | アカウントIDをどこにも書かない。ロールのARNはEnvironmentのSecretsに置く |

| 項目 | `github-image-source-stg` |
|---|---|
| 引き受けられるジョブ | `repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:environment:prd`（完全一致）。Environment `prd`を付けたジョブだけ |
| ECR | ログインと、`rc-backend-stg`とLambdaの関数（添付の処理とプロフィール画像）の`rc-<フォルダ名>-stg`のイメージの読み取り（リポジトリのURL、イメージのダイジェスト、イメージの取得）。書き込みはできない |
| Parameter Store | `/realtime-chat/stg/backend/verified-image-tag`の読み取り |
| Lambda | Lambdaの関数`rc-<フォルダ名>-stg`とその版と別名の`lambda:GetFunction`（別名`current`が指すイメージを読む） |

### prdのデプロイ用のロール

`github-deploy-prd`の権限は、stgの`github-deploy-stg`（「4. デプロイ用のロール」）と同じで、対象がprdのリソースです。違いは引き受けられるジョブです。

| 項目 | `github-deploy-prd` |
|---|---|
| 引き受けられるジョブ | `repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:environment:prd`（完全一致）。ジョブにEnvironmentを付けると`sub`の最後はブランチではなくEnvironmentの名前になる。mainだけから動かすことはEnvironmentの保護のルールで決める |
| ECR | ログインと、`rc-backend-prd`とLambdaの関数（添付の処理とプロフィール画像）の`rc-<フォルダ名>-prd`へのpush（イメージを写す）、`deployed-`のタグの追加 |
| Lambda | Lambdaの関数`rc-<フォルダ名>-prd`のlambrollでの作成と更新（「4. デプロイ用のロール」と同じ） |

ECRのpushの権限があるので、このロールはprdのECRにstgを通らないイメージもpushできます。このロールを引き受けられるのは承認された`deploy`のジョブだけです。

### 最初のデプロイ

1. Terraformの変更をdevelopにマージし、stgに手元からapplyする（`github-image-source-stg`ができる）
2. GitHubのEnvironment `prd`を作り、Required reviewersとDeployment branchesを設定する。mainにマージする前に作る。ワークフローが参照したEnvironmentがないと、GitHubは保護のルールのないEnvironmentを作り、承認なしでジョブを動かす
3. developからmainへのPRをマージし、prdに手元からapplyする（`github-deploy-prd`ができる）。mainへのマージで動いたrunは、承認してもEnvironmentのSecretsがないので、AWSに入れずに失敗する
4. outputの2つのロールのARNをEnvironment `prd`のSecretsに入れる
5. Actionsの画面でdeploy-prdをmainで動かし（Run workflow）、承認する
6. ターゲットグループのターゲットが2つhealthyで、1aと1cに分かれていることを確かめる

### Lambdaの関数

Lambdaの関数は、フォルダのまとまりごとに別のワークフローでデプロイします。

| まとまりのフォルダ | 関数 | stg | prd |
|---|---|---|---|
| `backend/ops/step-functions/` | Step Functionsから呼ぶ添付の処理の関数（compress-image、thumbnail-pdf、notify-result、compress-video、scan-result） | `deploy-step-functions-stg.yml` | `deploy-step-functions-prd.yml` |
| `backend/ops/avatar/` | APIが同期で呼ぶプロフィール画像の関数（avatar-image） | `deploy-avatar-stg.yml` | `deploy-avatar-prd.yml` |

stgのワークフローはdevelopへのpushで、prdのワークフローはmainへのpushで、まとまりのフォルダか自分のワークフローのファイルが変わったときに動きます。まとまりの関数は、まとまりのフォルダの直下の`Dockerfile`のあるフォルダです。

関数のイメージと設定は、ワークフローが[lambroll](https://github.com/fujiwara/lambroll)の`lambroll deploy`で更新します。

- 設定は関数ごと、環境ごとの`backend/ops/<まとまり>/<関数>/lambroll/<env>/function.json`に置きます。関数の名前、実行ロール、メモリ、タイムアウト、一時ストレージ、VPC、環境変数、アーキテクチャ、`PackageType: Image`を書きます。`Tags`は書かないので、lambrollはタグを変えません。
- 環境ごとに変わる値は、Terraformが書いた`/realtime-chat/<env>/lambroll/*`を`{{ ssm }}`で読みます。サブネットとSGはJSONの配列の文字列で置き、`function.json`にそのまま埋め込みます。
- イメージのURIは、ワークフローが環境変数`IMAGE_URI`で渡し、`function.json`が`{{ must_env }}`で読みます。
- 関数がなければ、`lambroll deploy`が作ります。
- `lambroll deploy`はデプロイのたびに版を発行し、別名`current`をその版に付け替えます。`lambroll rollback`は`current`を前の版に戻します。
- `--keep-versions 3`で、新しいほうの3つの版を残し、古い版を消します。ECRのライフサイクルポリシーは`deployed-`のタグのイメージを5個残すので（「ECRのイメージの残し方」）、残した版のイメージは消えません。
- Step Functions、EventBridge、APIは、別名を付けずに関数を呼びます。そのため、呼ばれるのは最新のコード（`$LATEST`）です。

どのワークフローも、まとまりの中で更新が要る関数だけを更新します。関数ごとに、その環境の関数の別名`current`が指すイメージのタグ`deployed-<commit>`のcommitを`aws lambda get-function --qualifier current`で読み、今のcommit（`github.sha`）と比べます。比べるのは`.github/scripts/changed-functions.sh`で、次のどれかに当たる関数を更新します。

- Run workflow（`workflow_dispatch`）で動かした
- 関数か別名`current`がない
- 動いているイメージのタグが`deployed-`で始まらない
- タグのcommitがgitにないか、今のcommitの祖先でない
- タグのcommitから今のcommitまでに、関数のフォルダ（`lambroll/`の設定を含む）かワークフローのファイル自身が変わった

動いている版と比べるので、デプロイが失敗した関数や、concurrencyで待っている間に取り消されたrunで配置されなかった関数も、次のrunで更新します。動いているイメージのタグのcommitは関数によって違います。

stgのワークフローは、最初のジョブ（`changes`）でstgの関数のタグを読んで更新する関数を決め、次のジョブのmatrixにします。更新する関数がなければ、更新のジョブを飛ばします。prdのワークフローは、Environment `prd`を付けたジョブの中で、prdのデプロイ用のロールでprdの関数のタグを読んでから、決めた関数だけを写して更新します。更新する関数がなければ、何もせずに成功で終えます。

stgのワークフローは、更新する関数のイメージをビルドしてstgのECR（`rc-<フォルダ名>-stg`）にpushし、`deployed-<commit の SHA の先頭12文字>`のタグを足して、stgの関数（`rc-<フォルダ名>-stg`）を`lambroll deploy`で更新します。

prdのワークフローは、更新する関数について、stgの関数の別名`current`が指すイメージを同じダイジェストのままprdのECR（`rc-<フォルダ名>-prd`）に写して、prdの関数（`rc-<フォルダ名>-prd`）を`lambroll deploy`で更新します。prdでイメージを作り直しません。ジョブはdeploy-prdと同じEnvironment `prd`を付けた1つで、承認はrunごとに1回です。ロールもdeploy-prdと同じものを使います。

stgの関数のイメージのタグは、stgのワークフローが付ける`deployed-<commit の SHA の先頭12文字>`です。関数ごとに次をすべて満たせば写します。

- stgの関数のイメージのタグが`deployed-`で始まる
- タグのcommitがmainの今のcommitに含まれる
- タグのcommitからmainの今のcommitまでに、関数のフォルダ（`backend/ops/<まとまり>/<フォルダ名>`）が変わっていない

満たさない関数は写さず、ほかの関数を写した後に理由を出して失敗で終えます。写す元はstgの関数の`ResolvedImageUri`（ダイジェスト）で指します。写し方は「イメージの写し方」と同じで、prdのECRには同じタグ`deployed-<SHA>`で置きます。

関数はTerraform（`infra/modules/aws/lambda`）とlambrollのどちらも作れます。Terraformは関数を作るときにECRにあるいちばん新しいイメージを使い、イメージがないとapplyが止まります。lambrollが先に関数を作ると、Terraformのapplyは同じ名前の関数を作れずに失敗します。そのため、関数がまだない環境には、ワークフローとapplyのどちらを先に動かしても、手を加えずには関数を置けません。
