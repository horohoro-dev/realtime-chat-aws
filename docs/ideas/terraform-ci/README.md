# Terraformの整形と静的検査をCIで動かす

- 状態：方式は決定、作業計画には未登録
- 下調べの日付：2026-12-15
- 作業の分け方：[issues.md](issues.md)

## 1. どんな機能か

PRを作ると、GitHub ActionsのCIが`terraform fmt -check`とtflintを動かし、整形されていないTerraformのファイルとtflintの違反があれば、必須チェック（`ci-result`）を失敗にします。

この文書で使う言葉は次のとおりです。

| 言葉 | 意味 |
|---|---|
| `terraform fmt` | Terraformに付いている整形のコマンド。`-check`を付けると、ファイルを書き換えずに、整形されていないファイルがあれば失敗する |
| tflint | Terraformの静的検査のツール。使っていない変数、型の書き忘れなどを見つける。AWSには接続しない |
| `make lint-infra` | リポジトリ直下の`Makefile`にある入口。`terraform fmt -check -recursive infra`とtflintを動かす |

## 2. 今の作り

- `make lint-infra`はあり、`make lint`に含まれています。手元で`make lint`を動かせば、整形とtflintを検査します。
- CI（`.github/workflows/ci.yml`）には、Terraformを検査するジョブがありません。`changes`のジョブにも`infra/`の判定がありません。
- Terraformのplanとapplyは、GitHub Actionsでは動かさず、手元から動かします（[ADR-0010](../../adr/0010-terraform-local-s3-backend.md)）。このため、CDの側に足すものはありません。
- `security-scan`のジョブのTrivyは、Terraformの設定ミス（misconfig）を見ていますが、整形は見ません。
- Claude Codeの、編集したファイルを整形するフック（`.claude/hooks/lint-edited-file.py`）は、`.tf`を扱いません。
- クラウドのセッションにはTerraformとtflintが入っていないので、`make lint`が`lint-infra`で失敗します（2026-12-15に、このリポジトリのクラウドのセッションで`make lint-infra`が`terraform: command not found`で失敗することを確かめた）。
- `mise.toml`のtflintの版は`"0"`で、0系の最新を入れる指定です。版が固定されていません。

## 3. CIのジョブ

`ci.yml`に`infra-lint`のジョブを足します。

- `changes`のジョブに`infra`の判定を足します。対象は`infra/**`、`Makefile`、`mise.toml`、`.github/workflows/ci.yml`です。`infra`が変わったときだけ`infra-lint`を動かします。
- `infra-lint`は`make lint-infra`を動かします。手元とCIで同じコマンドにするためです。
- `ci-result`の`needs`に`infra-lint`を足します。ブランチの保護の必須チェックは`ci-result`だけなので、ルールセットは変えません。
- 整形の違いをCIのログで見られるよう、`make lint-infra`の`terraform fmt`に`-diff`を足します。

### 3.1 Terraformの入れ方

2026-12-05にHashiCorpのCIが侵害され、リリースの署名鍵が流出した疑いがあります（[作業計画](../../roadmap.md)の4章）。このため、CIに入れるTerraformは次のように決めます。

- 版は、`infra/.terraform-version`の1.17.2です。侵害の前に公開された版です。
- `hashicorp/setup-terraform`のアクションは使いません。HashiCorpが管理するリポジトリのアクションで、侵害の調査が終わっていないためです。
- ワークフローの中で`releases.hashicorp.com`から`terraform_1.17.2_linux_amd64.zip`を取り、ワークフローに書いたSHA-256と比べてから展開します。合わなければジョブを失敗にします。
- SHA-256の値は、実装する人が`terraform_1.17.2_SHA256SUMS`から取り、そのSHA256SUMSの署名をHashiCorpの公開鍵で確かめてから書きます。値をワークフローに書いておけば、後で同じ名前のファイルが差し替えられても、CIが気づきます。

### 3.2 tflintの入れ方

- `terraform-linters/setup-tflint`のアクションを、コミットのハッシュで固定して使います。このリポジトリのアクションは、すべてハッシュで固定する決まりです（`.github/workflows/pinact.yaml`）。
- tflintの版は、`mise.toml`とCIで同じ版に固定します。実装する人が、その時点のtflintの最新の版を選び、`mise.toml`の`"0"`を置き換えます。tflintはHashiCorpの製品ではないので、版の制限はありません。
- tflintの規則は、tflintに組み込まれた`terraform`の規則だけを使っていて（`infra/modules/.tflint.hcl`）、プラグインを取ってきません。

### 3.3 terraform validateを動かさない理由

`terraform validate`は、`terraform init`でproviderを取ってくる必要があります。Terraform Registryの同期のトークンも流出した疑いがあるので、HashiCorpが調査の終わりを発表するまで、CIからはproviderを取ってきません。`terraform validate`は、作業計画の4章の「版を上げる」作業と一緒に見直します。

## 4. Claude Codeの側

- `.claude/hooks/lint-edited-file.py`に、`infra/`の`.tf`と`.tfvars`を`terraform fmt`で整形する処理を足します。Terraformが入っていなければ、今のほかのツールと同じく何もしません。
- クラウドのセッションで`make lint`が通るよう、`.claude/hooks/session-start.sh`でTerraformとtflintを入れます。Terraformは3.1と同じくSHA-256を確かめて入れます。

クラウドのセッションのネットワークが`releases.hashicorp.com`とGitHubのリリースに届くかは確かめていません。届かなければ、そのissueで環境の許可を人に相談します。

## 5. 決めたこと

- CIでは`make lint-infra`（`terraform fmt -check`とtflint）だけを動かし、`terraform validate`とplanは動かさない。
- Terraformは1.17.2を、ワークフローに書いたSHA-256で確かめて入れる。`hashicorp/setup-terraform`は使わない。
- tflintの版を固定する。
- 編集したファイルの整形のフックと、クラウドのセッションの準備にもTerraformを足す。

## 6. 作業計画での置き場所

CIの作業なので、Step 2（CI）の追加の作業として扱い、新しいStepは作らないことを勧めます。ほかの機能に依存せず、いつでも始められます。
