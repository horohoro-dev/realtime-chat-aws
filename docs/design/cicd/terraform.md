# TerraformのCI/CD

作成日：2026-12-01
更新日：2026-12-10

Terraformのplanとapplyを動かす仕組みの方針です。環境はstgとprdの2つで、それぞれ別のAWSアカウントにあります（[構成の全体像](../architecture.md)の3.10）。

stateは環境ごとのアカウントのS3に置き、planとapplyは手元から動かします。GitHub ActionsではTerraformを動かしません。この形を選んだ理由は[ADR-0010](../../adr/0010-terraform-local-s3-backend.md)にあります。手順は[Terraformを手元から動かす手順](../../operations/terraform-local.md)にあります。

## 1. 対象

| 環境 | Terraformのルート | state | 反映のきっかけ |
|---|---|---|---|
| stg | `infra/stg` | `s3://rc-tfstate-stg/stg/terraform.tfstate` | developへのマージ |
| prd | `infra/prd` | `s3://rc-tfstate-prd/prd/terraform.tfstate` | mainへのマージ |

- 2つの環境が使う共通のモジュールは`infra/modules/aws/`にあります。
- アプリのデプロイ（ECR、ECS）のCI/CDは[アプリのデプロイ](app-deploy.md)にあります。

## 2. 流れ

| きっかけ | すること |
|---|---|
| PRを作る | PRを作る人が、変えた環境のルートで手元からplanを動かし、PRの「planの要約」に`Plan:`の行と、作る、変える、消すリソースのアドレスを書く |
| developへのマージ | developでstgのplanを動かし、確かめたplanファイルをapplyする |
| mainへのマージ | mainでprdのplanを動かし、確かめたplanファイルをapplyする |
| applyの後 | PRに、applyしたことと`Apply complete!`の行を書き残す |

- planの値は手元の画面だけで確かめます。公開のリポジトリ、PR、ログには書きません。
- 手元だけの変更をapplyしないように、マージした後のブランチで、コミットしていない変更がない状態で動かします。

## 3. state

| 項目 | 内容 |
|---|---|
| バケット | `rc-tfstate-<環境>`。その環境のアカウントの東京リージョン。人がコンソールで作り、`infra/modules/aws/s3`の`aws_s3_bucket.tfstate`として管理する |
| 設定 | バージョニング、SSE-S3の暗号化、パブリックアクセスの全ブロック、TLSでない通信の拒否、古い版を90日で消す、`prevent_destroy` |
| ロック | S3のロックファイル（`use_lockfile = true`）。DynamoDBは使わない |

stateには、Terraformが値を書くシークレット（Cognitoのアプリのクライアントシークレット）が平文で入ります。読める主体は、そのアカウントのIAMの権限で限ります。

## 4. AWSの認証

- planとapplyは、その環境のアカウントの認証情報で動かします。`AWS_PROFILE`で作業する環境のプロファイルを選びます。
- applyはネットワーク、IAM、データベースなどすべてのリソースを作り変えるので、`AdministratorAccess`の権限で動かします。
- 違うアカウントの認証情報ではstateのバケットを読めないので、`terraform init`とplanが失敗します。

## 5. 版

- Terraformは`infra/.terraform-version`と`mise.toml`で、providerは`.terraform.lock.hcl`で固定します。
- `terraform init`には`-lockfile=readonly`を付け、lockファイルにない版やハッシュの合わないproviderを入れないようにします。
- 2026-12-05以降に公開されたTerraformとproviderは、まだ使いません（[ロードマップ](../../roadmap.md)の4章）。
