# Terraformを手元から動かす手順

作成日：2026-12-10
更新日：2026-12-16

stgとprdのplanとapplyは手元から動かします（[ADR-0010](../adr/0010-terraform-local-s3-backend.md)）。stateはそれぞれの環境のアカウントのS3のバケットに置きます。

| 環境 | ルート | stateのバケット | キー |
|---|---|---|---|
| stg | `infra/stg` | `rc-tfstate-stg` | `stg/terraform.tfstate` |
| prd | `infra/prd` | `rc-tfstate-prd` | `prd/terraform.tfstate` |

2章と3章はHCP Terraformから移したときにstgとprdで1回ずつ行った手順です（2026-12-10、#275）。stateを失って取り込み直すときにも使います。普段の変更は4章、新しい環境を作るときは5章の手順で行います。

## 1. 準備

### 1.1 版

- Terraformは1.17.2（`infra/.terraform-version`）を使います。`terraform version`で確かめます。
- providerは`.terraform.lock.hcl`の版（`hashicorp/aws` 6.44.0、`hashicorp/random` 3.8.1）を使います。`terraform init`には必ず`-lockfile=readonly`を付けます。lockファイルにない版やハッシュの合わないproviderを入れようとすると、initが失敗します。
- 2026-12-05にHashiCorpのCIが侵害され、リリースの署名鍵が流出した疑いがあります（[ロードマップ](../roadmap.md)の4章）。2026-12-05以降に公開されたTerraformとproviderは使いません。

### 1.2 道具

- AWS CLI v2
- Python 3（importのスクリプト`scripts/terraform_import/generate_imports.py`。標準ライブラリだけを使う）

### 1.3 AWSの認証

stgとprdのアカウントに、それぞれAWS CLIのプロファイルを作ります。IAM Identity Centerのプロファイルでも、IAMユーザーのアクセスキーでもかまいません。applyはネットワーク、IAM、データベースなどすべてのリソースを作り変えるので、`AdministratorAccess`の権限を使います。プロファイルの名前は`rc-terraform-stg`、`rc-terraform-prd`にします。`mk/aws.mk`（`make release-image`など）と`scripts/aws_cost_cutter/`は、`AWS_PROFILE`がなければこの名前を使います。

```bash
export AWS_PROFILE=rc-terraform-stg
```

```bash
aws sts get-caller-identity
```

`AWS_PROFILE`を作業する環境のプロファイルにしてからTerraformを動かします。違うアカウントの認証情報ではstateのバケットを読めないので、`terraform init`が失敗します。IAM Identity Centerのプロファイルなら、先に`aws sso login --profile rc-terraform-stg`でログインします。`~/.aws/config`の同じ名前のプロファイルに`sso_`で始まる設定があると、`~/.aws/credentials`のアクセスキーよりSSOが使われます。

### 1.4 ブランチ

- stgはdevelop、prdはmainの最新を使います。`git pull`してから動かします。
- `git status`でコミットしていない変更がないことを確かめます。手元だけの変更をapplyしません。

## 2. stateのバケットを作る（最初の1回）

stateを置くバケットはS3のコンソールで作ります。Terraformはstateを置く場所がないと動かないので、バケットだけはTerraformより先に作ります。作ったバケットは3章でほかのリソースと一緒に`module.s3.aws_s3_bucket.tfstate`（`infra/modules/aws/s3`）として取り込み、その後はTerraformで管理します。

その環境のアカウントにサインインし、「バケットを作成」で次のとおりに作ります。

| 項目 | 値 |
|---|---|
| リージョン | アジアパシフィック（東京）`ap-northeast-1` |
| バケットタイプ | 汎用 |
| バケット名 | `rc-tfstate-stg`（prdは`rc-tfstate-prd`）。`backend.tf`の`bucket`と同じにする |
| オブジェクト所有者 | ACL無効（既定のまま） |
| パブリックアクセスをすべてブロック | オン（既定のまま） |
| バケットのバージョニング | **有効にする** |
| 暗号化 | SSE-S3（既定のまま） |

ほかの設定（TLS以外の接続を拒むバケットポリシー、古い版を90日で消すライフサイクル）は、コンソールでは付けません。3章のapplyでTerraformが付けます。

- バケット名はS3の全体で一意です。ほかのアカウントに同じ名前があって作れないときは、`backend.tf`と`infra/modules/aws/s3/main.tf`の名前を変えるPRを先に出します。
- バケットには`prevent_destroy`を付けています。取り込んだ後はTerraformからは消せません。

## 3. 今あるリソースを取り込む（最初の1回）

stgで最後まで終えて、差分がないことを確かめてからprdに進みます。以下はstgの例です。

### 3.1 backendを初期化する

```bash
cd infra/stg
```

```bash
rm -rf .terraform
```

```bash
terraform init -reconfigure -lockfile=readonly
```

```bash
terraform state list
```

`.terraform/`にHCP Terraformの設定が残っていると、initがHCPからstateを移そうとして止まります。消してから`-reconfigure`で初期化します。`terraform state list`が何も出さないこと（stateが空であること）を確かめます。

### 3.2 空のstateでplanを作る

```bash
terraform plan -out=empty.tfplan
```

```bash
terraform show -json empty.tfplan > empty-plan.json
```

stateが空なので、planはすべてのリソースを「作る」と出します。**このplanはapplyしません。** applyすると、今あるリソースと同じものを作ろうとして失敗し、途中まで作ったものが残ります。

### 3.3 importブロックを作る

```bash
python3 ../../scripts/terraform_import/generate_imports.py empty-plan.json -o imports.tf
```

```bash
rm empty.tfplan empty-plan.json
```

スクリプトはplanで「作る」となったリソースごとに、AWSの読み取りのAPIでIDを調べ、`imports.tf`にimportブロックを書きます。取り込まないリソースは標準エラーと`imports.tf`の末尾に一覧で出ます。

一覧が次のものだけであることを確かめます。

| リソース | 理由 |
|---|---|
| `aws_acm_certificate_validation`（2つ） | importできない。作っても、検証が終わるのを待つだけでAWSは変わらない |
| `aws_main_route_table_association`（1つ） | importできない。作っても、今のメインのルートテーブルを同じものに付け直すだけ |
| `module.s3.aws_s3_bucket_policy.tfstate`、`module.s3.aws_s3_bucket_lifecycle_configuration.tfstate` | 2章でコンソールでは付けていない。applyで付く |
| まだapplyしていない変更で足したリソース | AWSにまだない。applyで作られる。2026-12-10のstgでは、PR #271の`module.sns`、`module.eventbridge`、`module.iam_role.aws_iam_role.chatbot[0]`がこれだった |

ほかに「AWSに見つからない」「調べられない」が出たら、applyに進みません。コンソールでそのリソースを探し、スクリプトの調べ方か、コードと実物のずれを直します。

- 全部が「調べられない」になり、理由が`Token has expired`などの認証のエラーなら、AWSの認証が切れています。ログインし直してからスクリプトだけを動かし直します（`empty-plan.json`は作り直さなくてよい）。
- 空のplanに出てこないリソースはスクリプトがimportブロックを作りません。`count`がまだ分からない値（ほかのリソースのARNなど）に左右されるリソースがそうなることがあります。3.4のplanのaddに、AWSにあるはずのリソースが出たら、AWSにあることを確かめてから`imports.tf`にimportブロックを手で足します。2026-12-10のstgでは、`module.iam_role.aws_iam_role_policy.ecs_task_api_attachments[0]`（IDは`rc-api-task-stg:attachments`）がこれだった

`imports.tf`と`empty-plan.json`には、アカウントIDの入ったARNが入ります。`.gitignore`に入っているので、コミットされません。

### 3.4 importのplanを確かめる

```bash
terraform plan -out=import.tfplan
```

最後の行の`Plan: <n> to import, <n> to add, <n> to change, <n> to destroy.`を見ます。DNSの名前解決が一時的に失敗する（`dial tcp: lookup ...: no such host`）ときは、`-parallelism=5`を付けて同時のリクエストを減らします。

import以外の変更は次のコマンドで一覧にします。

```bash
terraform show -json import.tfplan | jq -r '.resource_changes[] | select(.change.actions != ["no-op"]) | "\(.change.actions | join(","))\t\(.address)"'
```

updateで変わる属性の名前は次のコマンドで出します。値は出しません。

```bash
terraform show -json import.tfplan | jq -r '.resource_changes[] | select(.change.actions == ["update"]) | .address as $a | (.change.before // {}) as $b | (.change.after // {}) as $f | [(($b + $f) | keys[]) | select($b[.] != $f[.])] | "\($a)\t\(join(","))"'
```

**置き換え（`delete,create`）は次のものだけであること。** ほかに1つでもあればapplyしません。コードと実物がずれています。

| 置き換え | 理由と影響 |
|---|---|
| `module.secrets_manager.aws_secretsmanager_secret_version.django_secret_key`、`internal_token[0]`（stg） | 値をwrite-onlyの引数で書くので、importした`secret_string`と合わない。applyすると新しい値になる（3.6） |
| `module.cognito.aws_cognito_user_pool_client.backend` | importでは`generate_secret`がstateに入らないので、作り直しになる。クライアントIDとシークレットが新しくなる（3.6）。ユーザープールと利用者はそのまま |
| `module.cognito.aws_cognito_managed_login_branding.backend`、`module.secrets_manager.aws_secretsmanager_secret_version.cognito_client_secret` | 上のクライアントの作り直しに伴うもの |

**作る（`create`）は3.3の一覧のものだけであること。**

**updateは次のものだけであること。**

| update | 内容 |
|---|---|
| Terraformだけが持つ引数 | AWSから読めない引数が`null`から既定の値になる。`aws_route53_record`の`allow_overwrite`、`aws_cloudfront_function`の`publish`、`aws_db_instance`の`apply_immediately`、`skip_final_snapshot`、`final_snapshot_identifier`、`manage_master_user_password`、`aws_secretsmanager_secret`の`recovery_window_in_days`、`force_overwrite_replica_secret` |
| `aws_db_instance`の`engine_version` | AWSの値（例：`17.9`）から、コードの`17`になる。メジャーバージョンだけを送ると、RDSは今のマイナーバージョンが既定より古いときだけ上げるので、版は変わらない |
| `aws_db_parameter_group`の`parameter` | `rds.force_ssl = 1`を書き直す。PostgreSQL 17の既定の値と同じなので、動きは変わらない |
| `aws_lb_listener`の`default_action` | 転送先のターゲットグループは同じ。AWSが返す`forward`の形と、コードの書き方が違うだけ |
| `module.s3.aws_s3_bucket.tfstate`の`tags` | コンソールで作ったバケットに`Name`のタグが付く |
| `module.parameter_store.aws_ssm_parameter.ecspresso["cognito-client-id"]` | Cognitoのクライアントの作り直しで、新しいIDになる |

ほかのupdateはAWSがTerraformの外で変えられたか、コードが実物と違うことを示します。applyせずに、どちらに合わせるかを決めます。

### 3.5 applyする

```bash
terraform apply -parallelism=5 import.tfplan
```

```bash
rm imports.tf import.tfplan
```

```bash
terraform plan
```

最後のplanが`No changes.`になることを確かめます。

### 3.6 作り直したシークレットとクライアントに合わせる

3.4のとおり、applyでDjangoの`SECRET_KEY`（stgとprd）、内部向けのトークン（stg）、CognitoのアプリのクライアントのIDとシークレットが新しくなります。

- **APIのデプロイのワークフローを動かし直すまで、ログインできません。** APIのタスクは、クライアントIDをデプロイのときに、シークレットを起動のときに読むためです。stgはdeploy-stgをdevelopで、prdはdeploy-prdをmainで動かします。
- `SECRET_KEY`が変わると、ログインしている利用者のセッションが切れます。もう一度ログインすれば使えます。
- 結果を知らせるLambda（`rc-notify-result-stg`、`rc-scan-result-stg`）は、実行環境が続く間、前のトークンを使い続けます（`backend/ops/step-functions/*/handler.py`）。deploy-step-functions-stgをdevelopで動かし直すと、新しい実行環境に切り替わります。このワークフローはmainにないので、GitHubの画面に「Run workflow」が出ません。`gh workflow run deploy-step-functions-stg.yml --ref develop`で動かします。

## 4. 普段のplanとapply

### 4.1 PRを作るとき

- 変えた環境のルートで`terraform plan`を動かし、結果を確かめます。
- PRの「planの要約」には`Plan:`の行と、作る、変える、消すリソースのアドレスだけを書きます。値はリポジトリが公開なので書きません。値は手元のplanで確かめます。

### 4.2 マージした後

stgはdevelopに、prdはmainにマージした後にそのブランチで行います。

```bash
terraform plan -out=tfplan
```

```bash
terraform apply tfplan
```

```bash
rm tfplan
```

- planを確かめてからそのplanファイルをapplyします。`terraform apply`をplanファイルなしで動かしません。
- applyしたらPRに「applyした」と`Apply complete!`の行を書き残します。手元から動かしたapplyはほかに記録が残らないためです。

### 4.3 ロック

`use_lockfile = true`で、stateと同じ場所に`.tflock`のファイルを置いてロックします。ほかの人や別の端末がplanかapplyをしている間は、待つか失敗します。

途中で止まってロックが残ったときは、ほかに動いているものがないことを確かめてから外します。

```bash
terraform force-unlock <ロックの ID>
```

### 4.4 stateを前の版に戻す

バケットはバージョニングを有効にしています。applyがstateを壊したときは、S3のコンソールで`<環境>/terraform.tfstate`の「バージョン」から前の版をダウンロードして上げ直します。戻した後は`terraform plan`でstateと実物のずれを確かめます。古い版は90日で消えます。

## 5. 新しい環境を作るとき

Lambdaの関数はTerraformでは作らず、デプロイのワークフローがlambrollで作ります（[ADR-0013](../adr/0013-lambda-functions-with-lambroll.md)）。EventBridgeがscan-resultの関数を呼ぶ許可（`module.lambda.aws_lambda_permission.scan_result_from_eventbridge`）は、関数の別名`current`に付けるので、関数ができるまで作れません。新しい環境では、次の順で作ります。

1. 4.2の手順でapplyします。許可の作成だけが、関数か別名がないというエラーで失敗し、ほかのリソースはできます。
2. Actionsの画面で、Lambdaのデプロイのワークフローを動かします（Run workflow）。stgは`deploy-step-functions-stg.yml`と`deploy-avatar-stg.yml`をdevelopで、prdは`deploy-step-functions-prd.yml`と`deploy-avatar-prd.yml`をmainで動かします。関数と別名`current`ができます。prdはstgの関数のイメージを写すので、stgを先に済ませます。
3. もう一度4.2の手順でapplyします。planは許可の作成だけになります。
