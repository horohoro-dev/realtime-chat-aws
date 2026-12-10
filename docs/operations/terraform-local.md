# Terraform を手元から動かす手順

作成日：2026-12-10
更新日：2026-12-10

stg と prd の plan と apply は手元から動かします（[ADR-0010](../adr/0010-terraform-local-s3-backend.md)）。state は、それぞれの環境のアカウントの S3 のバケットに置きます。

| 環境 | ルート | state のバケット | キー |
|---|---|---|---|
| stg | `infra/stg` | `rc-tfstate-stg` | `stg/terraform.tfstate` |
| prd | `infra/prd` | `rc-tfstate-prd` | `prd/terraform.tfstate` |

2章と3章は、HCP Terraform から移したときに stg と prd で1回ずつ行った手順です（2026-12-10、#275）。state を失って取り込み直すときにも使います。普段の変更は4章の手順で行います。

## 1. 準備

### 1.1 版

- Terraform は 1.17.2（`infra/.terraform-version`）を使います。`terraform version` で確かめます。
- provider は `.terraform.lock.hcl` の版（`hashicorp/aws` 6.44.0、`hashicorp/random` 3.8.1）を使います。`terraform init` には必ず `-lockfile=readonly` を付けます。lock ファイルにない版や、ハッシュの合わない provider を入れようとすると、init が失敗します。
- 2026-12-05 に HashiCorp の CI が侵害され、リリースの署名鍵が流出した疑いがあります（[ロードマップ](../roadmap.md)の4章）。2026-12-05 以降に公開された Terraform と provider は使いません。

### 1.2 道具

- AWS CLI v2
- Python 3（import のスクリプト `scripts/terraform_import/generate_imports.py`。標準ライブラリだけを使う）

### 1.3 AWS の認証

stg と prd のアカウントに、それぞれ AWS CLI のプロファイルを作ります。IAM Identity Center のプロファイルでも、IAM ユーザーのアクセスキーでもかまいません。apply は、ネットワーク、IAM、データベースなどすべてのリソースを作り変えるので、`AdministratorAccess` の権限を使います。この文書では、プロファイルの名前を `rc-stg`、`rc-prd` とします。

```bash
export AWS_PROFILE=rc-stg
```

```bash
aws sts get-caller-identity
```

`AWS_PROFILE` を、作業する環境のプロファイルにしてから Terraform を動かします。違うアカウントの認証情報では、state のバケットを読めないので、`terraform init` が失敗します。IAM Identity Center のプロファイルなら、先に `aws sso login --profile rc-stg` でログインします。`~/.aws/config` の同じ名前のプロファイルに `sso_` で始まる設定があると、`~/.aws/credentials` のアクセスキーより SSO が使われます。

### 1.4 ブランチ

- stg は develop、prd は main の最新を使います。`git pull` してから動かします。
- `git status` で、コミットしていない変更がないことを確かめます。手元だけの変更を apply しません。

## 2. state のバケットを作る（最初の1回）

state を置くバケットは、S3 のコンソールで作ります。Terraform は state を置く場所がないと動かないので、バケットだけは Terraform より先に作ります。作ったバケットは、3章でほかのリソースと一緒に `module.s3.aws_s3_bucket.tfstate`（`infra/modules/aws/s3`）として取り込み、その後は Terraform で管理します。

その環境のアカウントにサインインし、「バケットを作成」で次のとおりに作ります。

| 項目 | 値 |
|---|---|
| リージョン | アジアパシフィック（東京）`ap-northeast-1` |
| バケットタイプ | 汎用 |
| バケット名 | `rc-tfstate-stg`（prd は `rc-tfstate-prd`）。`backend.tf` の `bucket` と同じにする |
| オブジェクト所有者 | ACL 無効（既定のまま） |
| パブリックアクセスをすべてブロック | オン（既定のまま） |
| バケットのバージョニング | **有効にする** |
| 暗号化 | SSE-S3（既定のまま） |

ほかの設定（TLS 以外の接続を拒むバケットポリシー、古い版を 90 日で消すライフサイクル）は、コンソールでは付けません。3章の apply で Terraform が付けます。

- バケット名は S3 の全体で一意です。ほかのアカウントに同じ名前があって作れないときは、`backend.tf` と `infra/modules/aws/s3/main.tf` の名前を変える PR を先に出します。
- バケットには `prevent_destroy` を付けています。取り込んだ後は、Terraform からは消せません。

## 3. 今あるリソースを取り込む（最初の1回）

stg で最後まで終えて、差分がないことを確かめてから prd に進みます。以下は stg の例です。

### 3.1 backend を初期化する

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

`.terraform/` に HCP Terraform の設定が残っていると、init が HCP から state を移そうとして止まります。消してから `-reconfigure` で初期化します。`terraform state list` が何も出さないこと（state が空であること）を確かめます。

### 3.2 空の state で plan を作る

```bash
terraform plan -out=empty.tfplan
```

```bash
terraform show -json empty.tfplan > empty-plan.json
```

state が空なので、plan はすべてのリソースを「作る」と出します。**この plan は apply しません。** apply すると、今あるリソースと同じものを作ろうとして失敗し、途中まで作ったものが残ります。

### 3.3 import ブロックを作る

```bash
python3 ../../scripts/terraform_import/generate_imports.py empty-plan.json -o imports.tf
```

```bash
rm empty.tfplan empty-plan.json
```

スクリプトは、plan で「作る」となったリソースごとに、AWS の読み取りの API で ID を調べ、`imports.tf` に import ブロックを書きます。取り込まないリソースは、標準エラーと `imports.tf` の末尾に一覧で出ます。

一覧が次のものだけであることを確かめます。

| リソース | 理由 |
|---|---|
| `aws_acm_certificate_validation`（2つ） | import できない。作っても、検証が終わるのを待つだけで AWS は変わらない |
| `aws_main_route_table_association`（1つ） | import できない。作っても、今のメインのルートテーブルを同じものに付け直すだけ |
| `module.s3.aws_s3_bucket_policy.tfstate`、`module.s3.aws_s3_bucket_lifecycle_configuration.tfstate` | 2章でコンソールでは付けていない。apply で付く |
| まだ apply していない変更で足したリソース | AWS にまだない。apply で作られる。2026-12-10 の stg では、PR #271 の `module.sns`、`module.eventbridge`、`module.iam_role.aws_iam_role.chatbot[0]` がこれだった |

ほかに「AWS に見つからない」「調べられない」が出たら、apply に進みません。コンソールでそのリソースを探し、スクリプトの調べ方か、コードと実物のずれを直します。

- 全部が「調べられない」になり、理由が `Token has expired` などの認証のエラーなら、AWS の認証が切れています。ログインし直してから、スクリプトだけを動かし直します（`empty-plan.json` は作り直さなくてよい）。
- 空の plan に出てこないリソースは、スクリプトが import ブロックを作りません。`count` が、まだ分からない値（ほかのリソースの ARN など）に左右されるリソースがそうなることがあります。3.4 の plan の add に、AWS にあるはずのリソースが出たら、AWS にあることを確かめてから、`imports.tf` に import ブロックを手で足します。2026-12-10 の stg では、`module.iam_role.aws_iam_role_policy.ecs_task_api_attachments[0]`（ID は `rc-api-task-stg:attachments`）がこれだった

`imports.tf` と `empty-plan.json` には、アカウント ID の入った ARN が入ります。`.gitignore` に入っているので、コミットされません。

### 3.4 import の plan を確かめる

```bash
terraform plan -out=import.tfplan
```

最後の行の `Plan: <n> to import, <n> to add, <n> to change, <n> to destroy.` を見ます。DNS の名前解決が一時的に失敗する（`dial tcp: lookup ...: no such host`）ときは、`-parallelism=5` を付けて同時のリクエストを減らします。

import 以外の変更は、次のコマンドで一覧にします。

```bash
terraform show -json import.tfplan | jq -r '.resource_changes[] | select(.change.actions != ["no-op"]) | "\(.change.actions | join(","))\t\(.address)"'
```

update で変わる属性の名前は、次のコマンドで出します。値は出しません。

```bash
terraform show -json import.tfplan | jq -r '.resource_changes[] | select(.change.actions == ["update"]) | .address as $a | (.change.before // {}) as $b | (.change.after // {}) as $f | [(($b + $f) | keys[]) | select($b[.] != $f[.])] | "\($a)\t\(join(","))"'
```

**置き換え（`delete,create`）は、次のものだけであること。** ほかに1つでもあれば apply しません。コードと実物がずれています。

| 置き換え | 理由と影響 |
|---|---|
| `module.secrets_manager.aws_secretsmanager_secret_version.django_secret_key`、`internal_token[0]`（stg） | 値を write-only の引数で書くので、import した `secret_string` と合わない。apply すると新しい値になる（3.6） |
| `module.cognito.aws_cognito_user_pool_client.backend` | import では `generate_secret` が state に入らないので、作り直しになる。クライアント ID とシークレットが新しくなる（3.6）。ユーザープールと利用者はそのまま |
| `module.cognito.aws_cognito_managed_login_branding.backend`、`module.secrets_manager.aws_secretsmanager_secret_version.cognito_client_secret` | 上のクライアントの作り直しに伴うもの |

**作る（`create`）は、3.3 の一覧のものだけであること。**

**update は、次のものだけであること。**

| update | 内容 |
|---|---|
| Terraform だけが持つ引数 | AWS から読めない引数が、`null` から既定の値になる。`aws_route53_record` の `allow_overwrite`、`aws_cloudfront_function` の `publish`、`aws_db_instance` の `apply_immediately`、`skip_final_snapshot`、`final_snapshot_identifier`、`manage_master_user_password`、`aws_secretsmanager_secret` の `recovery_window_in_days`、`force_overwrite_replica_secret` |
| `aws_db_instance` の `engine_version` | AWS の値（例：`17.9`）から、コードの `17` になる。メジャーバージョンだけを送ると、RDS は今のマイナーバージョンが既定より古いときだけ上げるので、版は変わらない |
| `aws_db_parameter_group` の `parameter` | `rds.force_ssl = 1` を書き直す。PostgreSQL 17 の既定の値と同じなので、動きは変わらない |
| `aws_lb_listener` の `default_action` | 転送先のターゲットグループは同じ。AWS が返す `forward` の形と、コードの書き方が違うだけ |
| `module.s3.aws_s3_bucket.tfstate` の `tags` | コンソールで作ったバケットに `Name` のタグが付く |
| `module.parameter_store.aws_ssm_parameter.ecspresso["cognito-client-id"]` | Cognito のクライアントの作り直しで、新しい ID になる |

ほかの update は、AWS が Terraform の外で変えられたか、コードが実物と違うことを示します。apply せずに、どちらに合わせるかを決めます。

### 3.5 apply する

```bash
terraform apply -parallelism=5 import.tfplan
```

```bash
rm imports.tf import.tfplan
```

```bash
terraform plan
```

最後の plan が `No changes.` になることを確かめます。

### 3.6 作り直したシークレットとクライアントに合わせる

3.4 のとおり、apply で Django の `SECRET_KEY`（stg と prd）、内部向けのトークン（stg）、Cognito のアプリのクライアントの ID とシークレットが新しくなります。

- **API のデプロイのワークフローを動かし直すまで、ログインできません。** API のタスクは、クライアント ID をデプロイのときに、シークレットを起動のときに読むためです。stg は deploy-stg を develop で、prd は deploy-prd を main で動かします。
- `SECRET_KEY` が変わると、ログインしている利用者のセッションが切れます。もう一度ログインすれば使えます。
- 結果を知らせる Lambda（`rc-notify-result-stg`、`rc-scan-result-stg`）は、実行環境が続く間、前のトークンを使い続けます（`backend/ops/step-functions/*/handler.py`）。deploy-step-functions-stg を develop で動かし直すと、新しい実行環境に切り替わります。このワークフローは main にないので、GitHub の画面に「Run workflow」が出ません。`gh workflow run deploy-step-functions-stg.yml --ref develop` で動かします。

## 4. 普段の plan と apply

### 4.1 PR を作るとき

- 変えた環境のルートで `terraform plan` を動かし、結果を確かめます。
- PR の「plan の要約」には、`Plan:` の行と、作る、変える、消すリソースのアドレスだけを書きます。値はリポジトリが公開なので書きません。値は手元の plan で確かめます。

### 4.2 マージした後

stg は develop に、prd は main にマージした後に、そのブランチで行います。

```bash
terraform plan -out=tfplan
```

```bash
terraform apply tfplan
```

```bash
rm tfplan
```

- plan を確かめてから、その plan ファイルを apply します。`terraform apply` を plan ファイルなしで動かしません。
- apply したら、PR に「apply した」と、`Apply complete!` の行を書き残します。手元から動かした apply は、ほかに記録が残らないためです。

### 4.3 ロック

`use_lockfile = true` で、state と同じ場所に `.tflock` のファイルを置いてロックします。ほかの人や別の端末が plan か apply をしている間は、待つか失敗します。

途中で止まってロックが残ったときは、ほかに動いているものがないことを確かめてから外します。

```bash
terraform force-unlock <ロックの ID>
```

### 4.4 state を前の版に戻す

バケットはバージョニングを有効にしています。apply が state を壊したときは、S3 のコンソールで `<環境>/terraform.tfstate` の「バージョン」から、前の版をダウンロードして上げ直します。戻した後は、`terraform plan` で、state と実物のずれを確かめます。古い版は 90 日で消えます。
