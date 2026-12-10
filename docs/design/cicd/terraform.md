# Terraform の CI/CD

作成日：2026-12-01
更新日：2026-12-10

Terraform の plan と apply を動かす仕組みの方針です。環境は stg と prd の2つで、それぞれ別の AWS アカウントにあります（[構成の全体像](../architecture.md)の 3.10）。

state は環境ごとのアカウントの S3 に置き、plan と apply は手元から動かします。GitHub Actions では Terraform を動かしません。この形を選んだ理由は [ADR-0010](../../adr/0010-terraform-local-s3-backend.md) にあります。手順は [Terraform を手元から動かす手順](../../operations/terraform-local.md) にあります。

## 1. 対象

| 環境 | Terraform のルート | state | 反映のきっかけ |
|---|---|---|---|
| stg | `infra/stg` | `s3://rc-tfstate-stg/stg/terraform.tfstate` | develop へのマージ |
| prd | `infra/prd` | `s3://rc-tfstate-prd/prd/terraform.tfstate` | main へのマージ |

- 2つの環境が使う共通のモジュールは `infra/modules/aws/` にあります。
- アプリのデプロイ（ECR、ECS）の CI/CD は [アプリのデプロイ](app-deploy.md) にあります。

## 2. 流れ

| きっかけ | すること |
|---|---|
| PR を作る | PR を作る人が、変えた環境のルートで手元から plan を動かし、PR の「plan の要約」に `Plan:` の行と、作る、変える、消すリソースのアドレスを書く |
| develop へのマージ | develop で stg の plan を動かし、確かめた plan ファイルを apply する |
| main へのマージ | main で prd の plan を動かし、確かめた plan ファイルを apply する |
| apply の後 | PR に、apply したことと `Apply complete!` の行を書き残す |

- plan の値は、手元の画面だけで確かめます。公開のリポジトリ、PR、ログには書きません。
- 手元だけの変更を apply しないように、マージした後のブランチで、コミットしていない変更がない状態で動かします。

## 3. state

| 項目 | 内容 |
|---|---|
| バケット | `rc-tfstate-<環境>`。その環境のアカウントの東京リージョン。人がコンソールで作り、`infra/modules/aws/s3` の `aws_s3_bucket.tfstate` として管理する |
| 設定 | バージョニング、SSE-S3 の暗号化、パブリックアクセスの全ブロック、TLS でない通信の拒否、古い版を 90 日で消す、`prevent_destroy` |
| ロック | S3 のロックファイル（`use_lockfile = true`）。DynamoDB は使わない |

state には、Terraform が値を書くシークレット（Cognito のアプリのクライアントシークレット）が平文で入ります。読める主体は、そのアカウントの IAM の権限で限ります。

## 4. AWS の認証

- plan と apply は、その環境のアカウントの認証情報で動かします。`AWS_PROFILE` で、作業する環境のプロファイルを選びます。
- apply はネットワーク、IAM、データベースなどすべてのリソースを作り変えるので、`AdministratorAccess` の権限で動かします。
- 違うアカウントの認証情報では、state のバケットを読めないので、`terraform init` と plan が失敗します。

## 5. 版

- Terraform は `infra/.terraform-version` と `mise.toml` で、provider は `.terraform.lock.hcl` で固定します。
- `terraform init` には `-lockfile=readonly` を付け、lock ファイルにない版や、ハッシュの合わない provider を入れないようにします。
- 2026-12-05 以降に公開された Terraform と provider は、まだ使いません（[ロードマップ](../../roadmap.md)の4章）。
