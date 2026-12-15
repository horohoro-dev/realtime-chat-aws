# Terraform の整形と静的検査の issue の案

[Terraform の整形と静的検査を CI で動かす](README.md)を作ると決めたときに登録する issue の案です。`.github/ISSUE_TEMPLATE/task.yml` の見出しに合わせてあり、`/tasks-to-issues` でそのまま登録できます。

登録の前に、[README.md](README.md) の内容を `docs/design/cicd/` の文書（例：`docs/design/cicd/terraform.md` に章を足す）に移し、issue の「参照する設計文書」をその章に書き換えます。

| 順 | 題名 | 依存 |
|---|---|---|
| A | CI で terraform fmt と tflint を動かす | なし |
| B | Claude Code の整形のフックとクラウドのセッションに Terraform を足す | A |

---

## A. CI で terraform fmt と tflint を動かす

### 背景

`make lint-infra` は手元でしか動いておらず、整形されていない Terraform のファイルや tflint の違反が、PR に入っても気づけない。

### 要件

- `mise.toml` の tflint の版 `"0"` を、実装する時点の最新の版に固定する。
- `Makefile` の `lint-infra`：`terraform fmt -check -recursive infra` に `-diff` を足す。
- `.github/workflows/ci.yml`：
  - `changes` のジョブに、`infra/**`、`Makefile`、`mise.toml`、`.github/workflows/ci.yml` を対象にする `infra` の出力を足す。
  - `infra-lint` のジョブを足す。`infra` が変わったときだけ動かす。
  - Terraform 1.17.2 を `releases.hashicorp.com` から取り、ワークフローに書いた SHA-256 と比べてから入れる。`hashicorp/setup-terraform` は使わない。SHA-256 は `terraform_1.17.2_SHA256SUMS` から取り、その署名を HashiCorp の公開鍵で確かめてから書く。確かめたことを PR に書く。
  - tflint は `terraform-linters/setup-tflint` をコミットのハッシュで固定して入れ、版は `mise.toml` と同じにする。
  - `make lint-infra` を動かす。
  - `ci-result` の `needs` に `infra-lint` を足す。
- 今のファイルで `make lint-infra` が失敗するなら、同じ PR で整形し、tflint の違反を直す。
- `docs/design/cicd/terraform.md` に、CI で整形と tflint を検査することを書く。

### 完了要件

- [ ] PR の CI で `infra-lint` が動き、成功する
- [ ] わざと整形を崩した `.tf` を一時的にコミットすると `infra-lint` と `ci-result` が失敗し、ログに差分が出ることを確かめ、そのコミットを取り消したことを PR に書く
- [ ] SHA-256 が合わないときにジョブが失敗することを、手元で値を変えて確かめたことを PR に書く
- [ ] `infra/` を変えない PR では `infra-lint` が skipped になる
- [ ] `make lint` が通る

### 対象外

- `terraform validate`、plan、apply を CI で動かすこと
- Claude Code のフックとクラウドのセッション（B）

### 依存する issue

なし

### 参照する設計文書

- docs/ideas/terraform-ci/README.md の 3

---

## B. Claude Code の整形のフックとクラウドのセッションに Terraform を足す

### 背景

Claude Code が `.tf` を編集しても整形されず、クラウドのセッションでは Terraform と tflint がないので `make lint` が失敗する。

### 要件

- `.claude/hooks/lint-edited-file.py`：`infra/` の下の `.tf` と `.tfvars` を、`terraform fmt <ファイル>` で整形する。`terraform` が見つからなければ何もしない。整形できない（構文の誤り）ときは、出力を返して Claude に直させる。
- `.claude/hooks/session-start.sh`：クラウドのセッション（`CLAUDE_CODE_REMOTE` が `true`）で、Terraform 1.17.2 と tflint を入れる。Terraform は A と同じ SHA-256 で確かめる。tflint の版は `mise.toml` と同じにする。すでに同じ版が入っていれば何もしない。
- クラウドのセッションのネットワークが `releases.hashicorp.com` か GitHub のリリースに届かなければ、作業を止め、環境の許可を人に相談する。
- `.claude/hooks/lint-edited-file.py` の冒頭の説明と、`INDEX.md` のフックの説明を直す。

### 完了要件

- [ ] 整形の崩れた `.tf` を編集すると、フックが整形するテストか、手で確かめた結果がある
- [ ] 新しいクラウドのセッションで `make lint` が通ることを確かめたことを PR に書く
- [ ] `make lint` と `make test` が通る

### 対象外

- 手元の PC の準備（`mise install` で入る）

### 依存する issue

A

### 参照する設計文書

- docs/ideas/terraform-ci/README.md の 4
