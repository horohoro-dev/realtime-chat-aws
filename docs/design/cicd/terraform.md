# TerraformのCI/CD

作成日：2026-12-01
更新日：2026-12-15

Terraformのplanとapplyを動かす仕組みの方針です。環境はstgとprdの2つで、それぞれ別のAWSアカウントにあります（[構成の全体像](../architecture.md)の3.10）。

stateは環境ごとのアカウントのS3に置き、planとapplyは手元から動かします。GitHub Actionsでplanとapplyは動かしません。CIで動かすのは、AWSに接続しない整形と静的検査だけです（6章）。この形を選んだ理由は[ADR-0010](../../adr/0010-terraform-local-s3-backend.md)にあります。手順は[Terraformを手元から動かす手順](../../operations/terraform-local.md)にあります。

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

## 6. 整形と静的検査

PRのCIが`terraform fmt -check`とtflintを動かし、整形されていないファイルとtflintの違反があれば、必須チェック（`ci-result`）を失敗にします。

| 言葉 | 意味 |
|---|---|
| `terraform fmt` | Terraformに付いている整形のコマンド。`-check`を付けると、ファイルを書き換えずに、整形されていないファイルがあれば失敗する |
| tflint | Terraformの静的検査のツール。使っていない変数、型の書き忘れなどを見つける。AWSには接続しない |
| `make lint-infra` | リポジトリ直下の`Makefile`にある入口。`terraform fmt -check -diff -recursive infra`とtflintを動かす。`make lint`にも含まれる |

### 6.1 CIのジョブ

- `.github/workflows/ci.yml`の`changes`のジョブが、`infra/**`、`Makefile`、`mise.toml`、`.github/workflows/ci.yml`が変わったかを判定します。変わったときだけ`infra-lint`のジョブが動きます。
- `infra-lint`は`make lint-infra`を動かします。手元とCIで同じコマンドにするためです。`-diff`を付けているので、整形の違いはCIのログに出ます。
- `ci-result`の`needs`に`infra-lint`があるので、ブランチ保護の必須チェックは`ci-result`のままです。

### 6.2 Terraformの入れ方

2026-12-05にHashiCorpのCIが侵害され、リリースの署名鍵が流出した疑いがあります（[ロードマップ](../../roadmap.md)の4章）。このため、CIでは次のようにTerraformを入れます。

- 版は`infra/.terraform-version`の版（1.17.2）です。侵害の前に公開された版です。
- HashiCorpが管理するアクション（`hashicorp/setup-terraform`）は使いません。侵害の調査が終わっていないためです。
- ジョブの中で`releases.hashicorp.com`から`terraform_<版>_linux_amd64.zip`を取り、ワークフローの`TERRAFORM_SHA256`と比べてから展開します。合わなければジョブを失敗にします。
- `TERRAFORM_SHA256`は、`terraform_1.17.2_SHA256SUMS`の値です。そのSHA256SUMSの署名を、HashiCorpの公開鍵（指紋`C874 011F 0AB4 0511 0D02 1055 3436 5D94 72D7 468F`）で確かめてから写しました。署名の日時は2026-11-11です。ただし、署名の日時は署名する側が決められるので、鍵が漏れていれば日時だけでは侵害の前のものだと言えません。守りの中心は、値をワークフローに書いて固定することです。後で同じ名前のファイルが差し替えられても、CIが気づきます。
- 版を上げるときは、同じ手順で`TERRAFORM_SHA256`も書き換えます。

### 6.3 tflintの入れ方

- `terraform-linters/setup-tflint`のアクションを、コミットのハッシュで固定して使います。このリポジトリのアクションは、すべてハッシュで固定する決まりです（`.github/workflows/pinact.yaml`）。
- tflintの版は、`mise.toml`とCIで同じ版（0.66.0）に固定します。CIでは、リリースの`checksums.txt`にある`tflint_linux_amd64.zip`のSHA-256を`checksums`に渡し、違うファイルなら止めます。
- tflintの規則は、tflintに組み込まれた`terraform`の規則だけを使い（`infra/modules/.tflint.hcl`）、プラグインを取ってきません。

### 6.4 terraform validateを動かさない理由

`terraform validate`は、`terraform init`でproviderを取ってくる必要があります。Terraform Registryの同期のトークンも流出した疑いがあるので、HashiCorpが調査の終わりを発表するまで、CIからはproviderを取ってきません。`terraform validate`は、ロードマップの4章の「版を上げる」作業と一緒に見直します。

### 6.5 Claude Codeの側

- 編集したファイルを整形するフック（`.claude/hooks/lint-edited-file.py`）で、`infra/`の`.tf`と`.tfvars`を`terraform fmt`で整形します。Terraformが入っていなければ、ほかのツールと同じく何もしません。
- 構文の誤りで整形できないときは、`terraform fmt`の出力をClaude Codeに返し、直させます。
- クラウドのセッションで`make lint`が通るよう、`.claude/hooks/session-start.sh`でTerraformとtflintを`~/.local/bin`に入れます。Terraformの版は`infra/.terraform-version`から、tflintの版（`mise.toml`と同じ）と両方のSHA-256は`.github/workflows/ci.yml`の`infra-lint`から読むので、CIと同じ値で確かめます。x86_64のときだけ入れます。同じ版が入っていれば何もしません。
- 入れられなかったとき（ネットワークが届かない、SHA-256が合わない）は警告を出し、uvとpnpmの準備は止めません。そのときは`make lint`が`lint-infra`で失敗します。
