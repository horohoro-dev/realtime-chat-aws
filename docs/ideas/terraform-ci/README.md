# Terraform の整形と静的検査を CI で動かす

- 状態：方式は決定、作業計画には未登録
- 下調べの日付：2026-12-15
- 作業の分け方：[issues.md](issues.md)

## 1. どんな機能か

PR を作ると、GitHub Actions の CI が `terraform fmt -check` と tflint を動かし、整形されていない Terraform のファイルと tflint の違反があれば、必須チェック（`ci-result`）を失敗にします。

この文書で使う言葉は次のとおりです。

| 言葉 | 意味 |
|---|---|
| `terraform fmt` | Terraform に付いている整形のコマンド。`-check` を付けると、ファイルを書き換えずに、整形されていないファイルがあれば失敗する |
| tflint | Terraform の静的検査のツール。使っていない変数、型の書き忘れなどを見つける。AWS には接続しない |
| `make lint-infra` | リポジトリ直下の `Makefile` にある入口。`terraform fmt -check -recursive infra` と tflint を動かす |

## 2. 今の作り

- `make lint-infra` はあり、`make lint` に含まれています。手元で `make lint` を動かせば、整形と tflint を検査します。
- CI（`.github/workflows/ci.yml`）には、Terraform を検査するジョブがありません。`changes` のジョブにも `infra/` の判定がありません。
- Terraform の plan と apply は、GitHub Actions では動かさず、手元から動かします（[ADR-0010](../../adr/0010-terraform-local-s3-backend.md)）。このため、CD の側に足すものはありません。
- `security-scan` のジョブの Trivy は、Terraform の設定ミス（misconfig）を見ていますが、整形は見ません。
- Claude Code の、編集したファイルを整形するフック（`.claude/hooks/lint-edited-file.py`）は、`.tf` を扱いません。
- クラウドのセッションには Terraform と tflint が入っていないので、`make lint` が `lint-infra` で失敗します（2026-12-15 に、このリポジトリのクラウドのセッションで `make lint-infra` が `terraform: command not found` で失敗することを確かめた）。
- `mise.toml` の tflint の版は `"0"` で、0 系の最新を入れる指定です。版が固定されていません。

## 3. CI のジョブ

`ci.yml` に `infra-lint` のジョブを足します。

- `changes` のジョブに `infra` の判定を足します。対象は `infra/**`、`Makefile`、`mise.toml`、`.github/workflows/ci.yml` です。`infra` が変わったときだけ `infra-lint` を動かします。
- `infra-lint` は `make lint-infra` を動かします。手元と CI で同じコマンドにするためです。
- `ci-result` の `needs` に `infra-lint` を足します。ブランチの保護の必須チェックは `ci-result` だけなので、ルールセットは変えません。
- 整形の違いを CI のログで見られるよう、`make lint-infra` の `terraform fmt` に `-diff` を足します。

### 3.1 Terraform の入れ方

2026-12-05 に HashiCorp の CI が侵害され、リリースの署名鍵が流出した疑いがあります（[作業計画](../../roadmap.md)の4章）。このため、CI に入れる Terraform は次のように決めます。

- 版は、`infra/.terraform-version` の 1.17.2 です。侵害の前に公開された版です。
- `hashicorp/setup-terraform` のアクションは使いません。HashiCorp が管理するリポジトリのアクションで、侵害の調査が終わっていないためです。
- ワークフローの中で `releases.hashicorp.com` から `terraform_1.17.2_linux_amd64.zip` を取り、ワークフローに書いた SHA-256 と比べてから展開します。合わなければジョブを失敗にします。
- SHA-256 の値は、実装する人が `terraform_1.17.2_SHA256SUMS` から取り、その SHA256SUMS の署名を HashiCorp の公開鍵で確かめてから書きます。値をワークフローに書いておけば、後で同じ名前のファイルが差し替えられても、CI が気づきます。

### 3.2 tflint の入れ方

- `terraform-linters/setup-tflint` のアクションを、コミットのハッシュで固定して使います。このリポジトリのアクションは、すべてハッシュで固定する決まりです（`.github/workflows/pinact.yaml`）。
- tflint の版は、`mise.toml` と CI で同じ版に固定します。実装する人が、その時点の tflint の最新の版を選び、`mise.toml` の `"0"` を置き換えます。tflint は HashiCorp の製品ではないので、版の制限はありません。
- tflint の規則は、tflint に組み込まれた `terraform` の規則だけを使っていて（`infra/modules/.tflint.hcl`）、プラグインを取ってきません。

### 3.3 terraform validate を動かさない理由

`terraform validate` は、`terraform init` で provider を取ってくる必要があります。Terraform Registry の同期のトークンも流出した疑いがあるので、HashiCorp が調査の終わりを発表するまで、CI からは provider を取ってきません。`terraform validate` は、作業計画の4章の「版を上げる」作業と一緒に見直します。

## 4. Claude Code の側

- `.claude/hooks/lint-edited-file.py` に、`infra/` の `.tf` と `.tfvars` を `terraform fmt` で整形する処理を足します。Terraform が入っていなければ、今のほかのツールと同じく何もしません。
- クラウドのセッションで `make lint` が通るよう、`.claude/hooks/session-start.sh` で Terraform と tflint を入れます。Terraform は 3.1 と同じく SHA-256 を確かめて入れます。

クラウドのセッションのネットワークが `releases.hashicorp.com` と GitHub のリリースに届くかは確かめていません。届かなければ、その issue で環境の許可を人に相談します。

## 5. 決めたこと

- CI では `make lint-infra`（`terraform fmt -check` と tflint）だけを動かし、`terraform validate` と plan は動かさない。
- Terraform は 1.17.2 を、ワークフローに書いた SHA-256 で確かめて入れる。`hashicorp/setup-terraform` は使わない。
- tflint の版を固定する。
- 編集したファイルの整形のフックと、クラウドのセッションの準備にも Terraform を足す。

## 6. 作業計画での置き場所

CI の作業なので、Step 2（CI）の追加の作業として扱い、新しい Step は作らないことを勧めます。ほかの機能に依存せず、いつでも始められます。
