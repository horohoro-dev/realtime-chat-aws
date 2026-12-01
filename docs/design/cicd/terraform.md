# Terraform の CI/CD

作成日：2026-12-01

Terraform の plan と apply を GitHub Actions で動かす仕組みの方針です。環境は stg と prd の2つで、それぞれ別の AWS アカウントにあります（[構成の全体像](../architecture.md)の 3.10）。

## 1. 対象

| 環境 | Terraform のルート | 反映のきっかけ |
|---|---|---|
| stg | `infra/stg` | develop へのマージ |
| prd | `infra/prd` | main へのマージ |

- 2つの環境が使う共通のモジュールは `infra/modules/aws/` にあります。
- Terraform のバージョンは `infra/.terraform-version` で決めます。
- アプリのデプロイ（ECR、ECS）の CI/CD は、この文書では扱いません。

## 2. 流れ

| きっかけ | 動くこと |
|---|---|
| develop 向けの PR | stg の plan |
| develop へのマージ | stg の plan、承認、apply |
| main 向けの PR | prd の plan |
| main へのマージ | prd の plan、承認、apply |

- マージのあとの apply は、そのマージで作った plan ファイル（tfplan）をそのまま使います。承認した人が見た plan と、実際に反映する内容を一致させるためです。
- plan を作ってから apply までの間に state が変わると、Terraform は保存した plan の apply を拒みます。そのときは、もう一度マージ後のワークフローを動かし直します。

## 3. 認証

- GitHub Actions の OIDC（GitHub が発行するトークンで AWS の IAM ロールを引き受ける仕組み）を使います。アクセスキーは使いません。
- IAM ロールは、環境ごとに plan 用と apply 用の2つを作ります。plan 用は読み取りの権限、apply 用は変更の権限を持ちます。
- apply 用のロールの信頼ポリシーは、トークンの `sub`（どのリポジトリのどの実行から来たかを表す値）を `environment:stg` または `environment:prd` に限ります。GitHub の Environments（4章）を通ったジョブだけが apply 用のロールを引き受けられます。
- `aws-actions/configure-aws-credentials` は `mask-aws-account-id: true` にし、アカウント ID をログで伏せます。
- `backend.tf` には名前付きのプロファイルを書きません。ローカルでは環境変数 `AWS_PROFILE` で環境を切り替えます。

## 4. 承認

- GitHub の Environments に stg と prd を作り、それぞれに承認者を設定します。
- apply のジョブは、その環境の Environment を指定します。承認者が承認するまで、apply のジョブは始まりません。
- PR の plan のジョブは Environment を指定しません。

## 5. ログ

このリポジトリは公開されていて、Actions のログは誰でも読めます。Terraform の出力には、リソースの ID や設定値が含まれます。そのため、Terraform の出力は Actions のログに出しません。

- `terraform init`、`plan`、`apply` の標準出力と標準エラーは、すべてファイルに書き出します。そのファイルを S3 に置きます（6章）。
- Actions のログに出してよいのは、plan の件数の行（`Plan: 1 to add, 0 to change, 0 to destroy.` の形）と、S3 に置いたファイルの場所だけです。
- `hashicorp/setup-terraform` は `terraform_wrapper: false` にします。ラッパーは Terraform の出力をステップの出力に入れるためです。
- `TF_LOG` は設定しません。デバッグのログには、より多くの値が出るためです。
- 失敗したときは、権限のある人が S3 のログを読みます。

## 6. plan ファイルとログの置き場所

`terraform plan -out` で作った tfplan には、機密の値が暗号化されずに入ります。Actions の artifact は公開リポジトリでは誰でも取れるので、tfplan を artifact にしません。plan のジョブと apply のジョブの間の受け渡しには S3 を使います。

- S3 のバケットは、環境ごとに、その環境のアカウントに1つずつ作ります。tfstate のバケットとは分けます。
- キーは実行ごとに分け、上書きしません。実行を表す値には `<run_id>-<run_attempt>` を使います。`run_id` はワークフローの実行の番号で、`run_attempt` は同じ実行をやり直した回数です。

| 接頭辞 | 置くもの | キーの例 | 保持期間 |
|---|---|---|---|
| `plans/` | tfplan | `plans/<run_id>-<run_attempt>/tfplan` | 7日 |
| `logs/` | init、plan、apply の出力 | `logs/<run_id>-<run_attempt>/plan.log` | 90日 |

- 保持期間は、S3 のライフサイクルのルールで、期間を過ぎたオブジェクトを消して守ります。
- apply のジョブは、plan のジョブがジョブの出力で渡したキーから tfplan を取ります。apply のジョブだけをやり直すと `run_attempt` が変わるので、自分の `run_attempt` からキーを作りません。

## 7. 動かす範囲

- フォークからの PR では動かしません。PR の head のリポジトリがこのリポジトリと同じときだけ動かします。
- `pull_request_target` は使いません。フォークのコードに、このリポジトリの権限を渡してしまうためです。
- ワークフローの `paths` で、環境ごとに動く範囲を絞ります。

| 環境 | 動くきっかけになるファイル |
|---|---|
| stg | `infra/stg/**`、`infra/modules/**`、`infra/.terraform-version`、stg のワークフローのファイル |
| prd | `infra/prd/**`、`infra/modules/**`、`infra/.terraform-version`、prd のワークフローのファイル |

- plan のジョブは、ブランチ保護の必須チェックにしません。`paths` に当たらない PR では plan が動かず、必須チェックにすると、その PR をマージできなくなるためです。
