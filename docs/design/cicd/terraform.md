# Terraform の CI/CD

作成日：2026-12-01

Terraform の plan と apply を動かす仕組みの方針です。環境は stg と prd の2つで、それぞれ別の AWS アカウントにあります（[構成の全体像](../architecture.md)の 3.10）。

- stg は HCP Terraform の VCS 連携で動かします（8章）。この形を選んだ理由は [ADR-0003](../adr/0003-terraform-hcp-terraform.md) にあります。
- prd は GitHub Actions で動かします（2章から7章）。この形を選んだ理由は [ADR-0002](../adr/0002-terraform-cicd-github-actions.md) にあります。prd も、stg と同じ HCP Terraform の形に移します。

## 1. 対象

| 環境 | Terraform のルート | 動かすところ | 反映のきっかけ |
|---|---|---|---|
| stg | `infra/stg` | HCP Terraform（8章） | develop へのマージ |
| prd | `infra/prd` | GitHub Actions（2章から7章） | main へのマージ |

- 2つの環境が使う共通のモジュールは `infra/modules/aws/` にあります。
- Terraform のバージョンは `infra/.terraform-version` で決めます。HCP Terraform のワークスペースは、このファイルを読まないので、同じバージョンをワークスペースの設定で選びます（8章）。
- アプリのデプロイ（ECR、ECS）の CI/CD は、この文書では扱いません。

## 2. 流れ

2章から7章は、GitHub Actions で動かす prd の仕組みです。

| きっかけ | 動くこと |
|---|---|
| main 向けの PR | prd の plan |
| main へのマージ | prd の plan、承認、apply |

- マージのあとの apply は、そのマージで作った plan ファイル（tfplan）をそのまま使います。承認した人が見た plan と、実際に反映する内容を一致させるためです。
- plan を作ってから apply までの間に state が変わると、Terraform は保存した plan の apply を拒みます。そのときは、もう一度マージ後のワークフローを動かし直します。
- マージのあとの plan に差分がなければ、apply のジョブは動かしません。承認を求めることもありません。

## 3. 認証

- GitHub Actions の OIDC（GitHub が発行するトークンで AWS の IAM ロールを引き受ける仕組み）を使います。アクセスキーは使いません。
- IAM ロールは、環境ごとに plan 用と apply 用の2つを作ります。plan 用は読み取りの権限、apply 用は変更の権限を持ちます。
- plan 用のロールは、PR のジョブからも引き受けられます。そのため、state を書き換えられないようにします。

| ロール | 権限 |
|---|---|
| plan 用 | `ReadOnlyAccess`、state 本体（`main.tfstate`）の読み取り、ロックファイル（`main.tfstate.tflock`）の読み書きと削除、CI のバケットの `plans/` と `logs/` への書き込み |
| apply 用 | `AdministratorAccess` |

- apply 用のロールは、信頼ポリシーで Environment を通ったジョブに限ります。ブランチや承認者は、信頼ポリシーでは区別できません。Environment の承認者、使えるブランチ、管理者の bypass の設定が、apply 用のロールを守る境目になります（4章）。
- apply 用のロールの信頼ポリシーは、トークンの `sub`（どのリポジトリのどの実行から来たかを表す値）を `environment:prd` に限ります。GitHub の Environments（4章）を通ったジョブだけが apply 用のロールを引き受けられます。
- このリポジトリのトークンの `sub` は、`repo:horohoro-dev@<オーナーの ID>/realtime-chat-aws@<リポジトリの ID>:<文脈>` の形です。名前のあとに GitHub の ID が付くので、信頼ポリシーにも ID を入れます。ID は API の `repos/horohoro-dev/realtime-chat-aws` の `.owner.id` と `.id` で分かり、秘密の値ではありません。

| ジョブ | `sub` の `<文脈>` |
|---|---|
| PR の plan | `pull_request` |
| マージのあとの plan | `ref:refs/heads/main` |
| apply | `environment:prd` |

- 信頼ポリシーと合わずにロールを引き受けられないときは、CloudTrail の `AssumeRoleWithWebIdentity` のイベントの `userIdentity.userName` で、実際に届いた `sub` を確かめます。
- `aws-actions/configure-aws-credentials` は `mask-aws-account-id: true` にし、アカウント ID をログで伏せます。
- ロールの ARN にはアカウント ID が入るので、ワークフローに書かず、GitHub の Secrets に置きます。

| Secret | 置き場所 | 値 |
|---|---|---|
| `AWS_ROLE_ARN_TERRAFORM_PLAN_PRD` | リポジトリの Secrets | prd の plan 用のロールの ARN |
| `AWS_ROLE_ARN_TERRAFORM_APPLY` | Environment の prd の Secrets | その環境の apply 用のロールの ARN |

- plan のジョブは Environment を通らないので、plan 用の ARN は、環境の名前を付けてリポジトリの Secrets に置きます。
- ARN の値は、`infra/prd` で `terraform output` を実行すると分かります。
- `backend.tf` には名前付きのプロファイルを書きません。ローカルでは環境変数 `AWS_PROFILE` で環境を切り替えます。
- `backend.tf` は `use_lockfile = true` にし、S3 のロックファイルで state をロックします。GitHub Actions の `concurrency` は CI の実行どうししか順番にしないので、ローカルからの apply と CI の apply が重なったときは、このロックで防ぎます。
- `id-token: write` は、ロールを引き受けるジョブ（plan、apply と、それを呼ぶジョブ）にだけ付けます。ワークフロー全体の既定は `contents: read` です。同じジョブに、結果を PR にコメントするための `pull-requests: write` も付けます（5章）。

## 4. 承認

- GitHub の Environments に prd を作り、次を設定します。
  - 承認者（Required reviewers）
  - 使えるブランチ（main）
  - 管理者が承認を飛ばせる設定（Allow administrators to bypass）を外す
- apply のジョブは、その環境の Environment を指定します。承認者が承認するまで、apply のジョブは始まりません。
- PR の plan のジョブは Environment を指定しません。

## 5. ログ

このリポジトリは公開されていて、Actions のログは誰でも読めます。Terraform の出力には、リソースの ID や設定値が含まれます。そのため、Terraform の出力は Actions のログに出しません。

- `terraform init`、`plan`、`apply` の標準出力と標準エラーは、すべてファイルに書き出します。そのファイルを S3 に置きます（6章）。
  - S3 に上げる処理は、terraform を動かすステップとは別の、失敗や取り消しのときも動くステップ（`if: always()`）にします。途中で止まった apply は AWS を一部だけ変えていることがあり、そのときのログが手がかりになるためです。
  - terraform を動かすステップには、ジョブより短い時間の上限（plan は15分、apply は25分）を付けます。ステップが時間切れで止まっても、ログを上げるステップが動く時間を残すためです。
- Actions のログに出してよいのは、次に書く結果の報告と、S3 に置いたファイルの場所だけです。
- plan と apply のジョブは、`.github/scripts/terraform-report.sh` で結果の報告を作り、Job Summary、ジョブの標準出力、PR のコメントの3か所に同じ内容を出します。承認する人が、何が作られ、何が消えるかを Actions の画面と PR で確かめられるようにするためです。Job Summary は API で読めないので、標準出力と PR のコメントにも出し、API からも同じ内容を読めるようにします。
  - 報告に入れるのは、件数の行（`Plan: 1 to add, 0 to change, 0 to destroy.`、`Apply complete! Resources: ...` の形）、plan で変わるリソースの一覧、S3 のログの場所と、そのログを見るコマンド（`aws s3 cp s3://<バケット>/<キー> -`）です。コマンドは、その環境のアカウントの認証情報で動かします。
  - plan や apply が失敗したときも、ログの場所とコマンドを出します（`if: always()`）。
  - PR の plan はその PR に、マージのあとの plan と apply は、その commit が入った PR にコメントします。PR、環境、種類（plan、apply）、きっかけ（`pull_request`、`push`）ごとにコメントを1つにし、2回目からは更新します。コメントに失敗しても、ジョブは失敗にしません。
  - コメントには `GITHUB_TOKEN` を使うので、plan と apply のジョブと、それを呼ぶジョブに `pull-requests: write` を付けます。
  - 一覧に出すのは、操作（create、update、delete、replace、move、import など）、リソースのアドレス、移動元のアドレスだけです。`terraform show -json` の結果から `.github/scripts/terraform-plan-summary.jq` で取り出し、値（`change.before`、`change.after`）は読みません。
  - アドレスは、コードに書いてあるリソースの名前と、`for_each` や `count` のキーから成ります。そのため、`for_each` のキーに秘密の値や公開しない値（アカウント ID など）を使いません。
  - `terraform show` や `jq` のエラーの文には plan の値が入りうるので、ログ、Summary、コメントのどれにも出しません。一覧を作れないときは、その旨だけを出し、ジョブは失敗にしません。
- `hashicorp/setup-terraform` は `terraform_wrapper: false` にします。ラッパーは Terraform の出力をステップの出力に入れるためです。
- `TF_LOG` は設定しません。デバッグのログには、より多くの値が出るためです。
- 失敗したときや、値を見たいときは、権限のある人が S3 のログを読みます。

## 6. plan ファイルとログの置き場所

`terraform plan -out` で作った tfplan には、機密の値が暗号化されずに入ります。Actions の artifact は公開リポジトリでは誰でも取れるので、tfplan を artifact にしません。plan のジョブと apply のジョブの間の受け渡しには S3 を使います。

- S3 のバケットは、環境ごとに、その環境のアカウントに1つずつ作ります。tfstate のバケットとは分けます。
- キーは実行ごとに分け、上書きしません。実行を表す値には `<run_id>-<run_attempt>` を使います。`run_id` はワークフローの実行の番号で、`run_attempt` は同じ実行をやり直した回数です。
- キーには環境の名前（`prd`）も入れ、どの環境の実行かをキーで分かるようにします。

| 接頭辞 | 置くもの | キーの例 | 保持期間 |
|---|---|---|---|
| `plans/` | tfplan | `plans/prd/<run_id>-<run_attempt>/tfplan` | 7日 |
| `logs/` | init と plan、init と apply の出力 | `logs/prd/<run_id>-<run_attempt>/plan.log`、`apply.log` | 90日 |

- tfplan を S3 に置くのは、マージのあとの plan で差分があったときだけです。PR の plan の tfplan は apply に使わないので置きません。

- 保持期間は、S3 のライフサイクルのルールで、期間を過ぎたオブジェクトを消して守ります。
- apply のジョブは、plan のジョブがジョブの出力で渡したキーから tfplan を取ります。apply のジョブだけをやり直すと `run_attempt` が変わるので、自分の `run_attempt` からキーを作りません。
- plan 用のロールは PR のジョブも引き受けられ、`plans/` に書き込めるので、S3 の tfplan は置き換えられえます。そこで plan のジョブは、tfplan の SHA-256 をジョブの出力で渡します。apply のジョブは、S3 から取った tfplan の SHA-256 がそれと一致するときだけ apply します。ジョブの出力は、PR のジョブからは変えられません。

## 7. 動かす範囲

- フォークからの PR では動かしません。PR の head のリポジトリがこのリポジトリと同じときだけ動かします。
- `pull_request_target` は使いません。フォークのコードに、このリポジトリの権限を渡してしまうためです。
- ワークフローは、環境ごとのファイルと、2つの環境が使う共通のファイルに分けます。

| ファイル | 中身 |
|---|---|
| `.github/workflows/terraform.yml` | plan と apply のジョブ。`workflow_call` で、環境の名前と、plan 用のロールの ARN を入れた Secret の名前を受け取る |
| `.github/workflows/terraform-prd.yml` | prd の動くきっかけ、`concurrency`、plan 用のロールの Secret の名前を決め、`terraform.yml` を呼ぶ |
| `.github/scripts/terraform-plan-summary.jq` | `terraform show -json` の結果から、Job Summary に出す変わるリソースの一覧を作る（5章） |
| `.github/scripts/terraform-report.sh` | plan と apply の結果の報告を作り、Job Summary、標準出力、PR のコメントに出す（5章） |

- 呼び出し元は `secrets: inherit` で、Secrets を `terraform.yml` に渡します。
- `terraform.yml` では、`workflow_call` の `secrets` で Secret を宣言しません。宣言しなければ、`environment` を指定した apply のジョブは、その Environment の Secrets の値を読めます。
  - 宣言して呼び出し元から渡さなかった Secret は、`environment` を指定した apply のジョブで空になりました（stg で確かめた）。
  - 宣言して呼び出し元から値を渡した場合は、Environment に同じ名前の Secret があれば、そちらの値を使います（[GitHub のドキュメント](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows)）。この形は確かめていません。
- plan のジョブは、受け取った名前の Secret（`AWS_ROLE_ARN_TERRAFORM_PLAN_PRD`）を読みます。
- apply のジョブは `environment` を指定するので、その Environment の Secrets の `AWS_ROLE_ARN_TERRAFORM_APPLY` を読みます。
- ワークフローの `paths` で、環境ごとに動く範囲を絞ります。

| 環境 | 動くきっかけになるファイル |
|---|---|
| prd | `infra/prd/**`、`infra/modules/**`、`infra/.terraform-version`、`terraform-prd.yml`、`terraform.yml`、`terraform-plan-summary.jq`、`terraform-report.sh` |

- plan のジョブは、ブランチ保護の必須チェックにしません。`paths` に当たらない PR では plan が動かず、必須チェックにすると、その PR をマージできなくなるためです。
- 同じ環境のワークフローは、`concurrency` のグループ（`terraform-prd`）で1つずつ動かし、実行中のものは取り消しません。PR の plan も同じグループに入るので、承認を待っている apply があると、PR の plan はその後ろで待ちます。
- GitHub の `concurrency` で待てる実行は、グループごとに1つだけです。待っている実行があるところに新しい実行が来ると、待っていたほうは取り消されます。取り消された PR の plan は、Actions の画面から動かし直します。

## 8. HCP Terraform（stg）

stg の plan と apply は、HCP Terraform のワークスペースが GitHub の変更を見て動かします。GitHub Actions のワークフローはありません。

### 8.1 流れ

| きっかけ | 動くこと |
|---|---|
| develop 向けの PR | speculative plan（state を変えない plan）。結果へのリンクが PR のチェックに付く |
| develop へのマージ | plan。人がワークスペースの画面で「Confirm & Apply」を押すと apply |

- run が動くのは、`infra/stg` と `infra/modules` の下のファイルが変わったときだけです。
- HCP Terraform は、フォークからの PR では plan を動かしません。
- plan と apply の中身は、値まで含めて HCP の画面で見られます。見られるのは、HCP の組織 `horohoro-dev` に入っている人だけです。

### 8.2 ワークスペースの設定

ワークスペースの設定は HCP の画面で行い、コードには残りません。設定を変えたら、この表も直します。

| 項目 | 値 |
|---|---|
| 組織 | `horohoro-dev` |
| プロジェクト | `realtime-chat` |
| ワークスペース | `realtime-chat-stg` |
| ワークフロー | Version control workflow（GitHub App で `horohoro-dev/realtime-chat-aws` だけに入れる） |
| Terraform working directory | `infra/stg` |
| Auto-apply | オフ（Manual apply） |
| VCS trigger type | Branch-based |
| VCS branch | `develop` |
| Automatic run triggering | Only trigger runs when files in specified paths change（Prefixes：`infra/stg`、`infra/modules`） |
| Automatic speculative plans | オン |
| Terraform Version | `infra/.terraform-version` と同じ |

### 8.3 AWS の認証

HCP Terraform の動的な認証情報（dynamic provider credentials）を使います。run ごとに HCP Terraform が OIDC のトークンを発行し、そのトークンで IAM ロールを引き受けます。アクセスキーは使いません。

| ロール | 権限 | 信頼ポリシーで許す `sub` |
|---|---|---|
| `hcp-terraform-plan-stg` | `ReadOnlyAccess` | `organization:horohoro-dev:project:realtime-chat:workspace:realtime-chat-stg:run_phase:plan` |
| `hcp-terraform-apply-stg` | `AdministratorAccess` | 同じワークスペースの `run_phase:apply` |

- OIDC プロバイダー（`https://app.terraform.io`、audience は `aws.workload.identity`）とロールは、`infra/modules/aws/iam_role` にあります。
- PR の speculative plan も `run_phase` は `plan` なので、plan 用のロールを引き受けます。
- 組織、プロジェクト、ワークスペースの名前を HCP 側で変えると、信頼ポリシーと合わなくなり、ロールを引き受けられなくなります。

ワークスペースには、次の環境変数（Environment variable）を入れます。どれも Sensitive にはしません。

| 変数 | 値 |
|---|---|
| `TFC_AWS_PROVIDER_AUTH` | `true` |
| `TFC_AWS_PLAN_ROLE_ARN` | stg の output `role_arn_hcp_terraform_plan` |
| `TFC_AWS_APPLY_ROLE_ARN` | stg の output `role_arn_hcp_terraform_apply` |

### 8.4 手元からの操作

- 手元で動かす前に、`terraform login` で HCP Terraform のトークンを作ります。
- 手元の `terraform plan` は、手元の設定をワークスペースに上げて HCP の上で動きます。AWS にはワークスペースの変数のロールで入るので、手元の AWS の認証情報はいりません。
- VCS 連携のワークスペースでは、手元からの `terraform apply` はできません。apply は develop へのマージから動かします。
