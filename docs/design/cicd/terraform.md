# Terraform の CI/CD

作成日：2026-12-01
更新日：2026-12-10

Terraform の plan と apply を動かす仕組みの方針です。環境は stg と prd の2つで、それぞれ別の AWS アカウントにあります（[構成の全体像](../architecture.md)の 3.10）。

plan と apply は、どちらの環境も HCP Terraform の VCS 連携で動かします。GitHub Actions では Terraform を動かしません。この形を選んだ理由は [ADR-0003](../../adr/0003-terraform-hcp-terraform.md) にあります。

## 0. HCP Terraform が使えない間の運用

2026-12-09 から、HCP Terraform はセキュリティインシデントで止まっています。その間は、1章から5章の仕組みを使いません。代わりに次のようにします（[ADR-0010](../../adr/0010-terraform-local-s3-backend.md)）。

| 項目 | HCP Terraform が使えない間 |
|---|---|
| state | 環境ごとのアカウントの S3 のバケット（`horohoro-dev-rc-tfstate-<環境>`）。人がコンソールで作り、`infra/<環境>` の `module.tfstate_bucket` に取り込む |
| ロック | S3 のロックファイル（`use_lockfile = true`） |
| plan | 手元から。PR を作る人が動かし、PR に `Plan:` の行と変わるリソースのアドレスを書く |
| apply | 手元から。stg は develop へ、prd は main へのマージの後に、そのブランチで動かす |
| AWS の認証 | IAM Identity Center の、その環境のアカウントの認証情報 |
| 版 | Terraform 1.17.2 と、lock ファイルの provider に固定する |

- 手順は [Terraform を手元から動かす手順](../../operations/terraform-local.md) にあります。
- HCP 用の IAM ロール（4章）は残していますが、全部を拒否するインラインポリシーを付けて止めています（#274）。
- 1章から5章は、HCP Terraform に戻すときの設定として残します。

## 1. 対象

| 環境 | Terraform のルート | ワークスペース | 反映のきっかけ |
|---|---|---|---|
| stg | `infra/stg` | `realtime-chat-stg` | develop へのマージ |
| prd | `infra/prd` | `realtime-chat-prd` | main へのマージ |

- 2つの環境が使う共通のモジュールは `infra/modules/aws/` にあります。
- Terraform のバージョンは `infra/.terraform-version` で決めます。HCP Terraform のワークスペースは、このファイルを読まないので、同じバージョンをワークスペースの設定で選びます（3章）。
- アプリのデプロイ（ECR、ECS）の CI/CD は [アプリのデプロイ](app-deploy.md) にあります。

## 2. 流れ

| きっかけ | 動くこと |
|---|---|
| develop 向けの PR | stg の speculative plan（state を変えない plan）。結果へのリンクが PR のチェックに付く |
| develop へのマージ | stg の plan。人がワークスペースの画面で「Confirm & Apply」を押すと apply |
| main 向けの PR | prd の speculative plan |
| main へのマージ | prd の plan。人がワークスペースの画面で「Confirm & Apply」を押すと apply |

- run が動くのは、その環境のルート（`infra/stg` か `infra/prd`）と `infra/modules` の下のファイルが変わったときだけです。
- HCP Terraform は、フォークからの PR では plan を動かしません。
- plan と apply の中身は、値まで含めて HCP の画面で見られます。見られるのは、HCP の組織 `horohoro-dev` に入っている人だけです。
- 無料のプランで同時に動かせる run は1つです。ほかの run が動いているあいだ、新しい run は待ちます。

## 3. ワークスペースの設定

ワークスペースの設定は HCP の画面で行い、コードには残りません。設定を変えたら、この表も直します。

| 項目 | stg | prd |
|---|---|---|
| 組織 | `horohoro-dev` | 同じ |
| プロジェクト | `realtime-chat` | 同じ |
| ワークスペース | `realtime-chat-stg` | `realtime-chat-prd` |
| ワークフロー | Version control workflow（GitHub App で `horohoro-dev/realtime-chat-aws` だけに入れる） | 同じ |
| Terraform working directory | `infra/stg` | `infra/prd` |
| Auto-apply | オフ（Manual apply） | 同じ |
| VCS trigger type | Branch-based | 同じ |
| VCS branch | `develop` | `main` |
| Automatic run triggering | Only trigger runs when files in specified paths change（Prefixes：`infra/stg`、`infra/modules`） | 同じ（Prefixes：`infra/prd`、`infra/modules`） |
| Automatic speculative plans | オン | 同じ |
| Terraform Version | `infra/.terraform-version` と同じ | 同じ |

## 4. AWS の認証

HCP Terraform の動的な認証情報（dynamic provider credentials）を使います。run ごとに HCP Terraform が OIDC のトークンを発行し、そのトークンで IAM ロールを引き受けます。アクセスキーは使いません。

| ロール | 権限 | 信頼ポリシーで許す `sub` |
|---|---|---|
| `hcp-terraform-plan-<env>` | `ReadOnlyAccess` と、Terraform が値を書くシークレットの `secretsmanager:GetSecretValue`（stg は Cognito のクライアントシークレット） | `organization:horohoro-dev:project:realtime-chat:workspace:realtime-chat-<env>:run_phase:plan` |
| `hcp-terraform-apply-<env>` | `AdministratorAccess` | 同じワークスペースの `run_phase:apply` |

- `<env>` は `stg` か `prd` です。ロールは環境ごとに、その環境のアカウントにあります。
- OIDC プロバイダー（`https://app.terraform.io`、audience は `aws.workload.identity`）とロールは、`infra/modules/aws/iam_role` にあります。
- PR の speculative plan も `run_phase` は `plan` なので、plan 用のロールを引き受けます。
- `ReadOnlyAccess` は Secrets Manager の値を読めません。`aws_secretsmanager_secret_version` に `secret_string` で値を書くと、plan の refresh で値を読むので、そのシークレットを `iam_role` の `hcp_plan_readable_secret_arns` に入れます。write-only の引数（`secret_string_wo`）で書くシークレット（Django の `SECRET_KEY`）は、refresh で値を読まないので要りません。plan が読める値は、値を作るリソースの属性として state にも入っているものに限ります。
- 組織、プロジェクト、ワークスペースの名前を HCP 側で変えると、信頼ポリシーと合わなくなり、ロールを引き受けられなくなります。

ワークスペースには、次の環境変数（Environment variable）を入れます。どれも Sensitive にはしません。

| 変数 | 値 |
|---|---|
| `TFC_AWS_PROVIDER_AUTH` | `true` |
| `TFC_AWS_PLAN_ROLE_ARN` | その環境の output `role_arn_hcp_terraform_plan` |
| `TFC_AWS_APPLY_ROLE_ARN` | その環境の output `role_arn_hcp_terraform_apply` |

## 5. 手元からの操作

- 手元で動かす前に、`terraform login` で HCP Terraform のトークンを作ります。
- 手元の `terraform plan` は、手元の設定をワークスペースに上げて HCP の上で動きます。AWS にはワークスペースの変数のロールで入るので、手元の AWS の認証情報はいりません。
- 上げるファイルは、リポジトリの直下の `.terraformignore` で `infra/` の下だけに絞っています。
- VCS 連携のワークスペースでは、手元からの `terraform apply` はできません。apply は、そのワークスペースが追うブランチへのマージから動かします。
