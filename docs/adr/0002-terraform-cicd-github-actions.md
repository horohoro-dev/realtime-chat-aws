# ADR-0002 Terraform の plan と apply を GitHub Actions で動かし、出力の全文を S3 に置く

- 状態：置き換え（[ADR-0003](0003-terraform-hcp-terraform.md)）
- 日付：2026-12-03

## 背景

Terraform の plan と apply を、どこで、どう動かすかを決める必要があります。

- このリポジトリは公開されています。GitHub Actions のログと Job Summary は、誰でも読めます。見られる人を絞る設定はありません。
- plan と apply の出力には、リソースの ID、ARN、設定の値が入ります。`sensitive = true` を付けても伏せられるのは CLI の出力の一部だけで、state と plan ファイル（tfplan）には値が残ります（[HashiCorp](https://developer.hashicorp.com/terraform/language/manage-sensitive-data)）。
- 作っているのは一人です。レビューや承認をする人も、同じ一人です。
- 環境は stg と prd の2つで、それぞれ別の AWS アカウントにあります。

## 決定

GitHub Actions で plan と apply を動かし、Terraform の出力の全文は Actions の外の S3 に置きます。仕組みの詳細は [Terraform の CI/CD](../design/cicd/terraform.md) にあります。

- AWS には GitHub Actions の OIDC で入ります。アクセスキーは使いません。plan 用と apply 用のロールを分けます。
- `terraform init`、`plan`、`apply` の出力は、すべて環境ごとの S3 のバケットに置きます。
- Actions に出すのは、plan の件数の行と、変わるリソースのアドレスと操作（作る、変える、消すなど）の一覧だけにします。一覧は Job Summary に出します。アドレスはコードに書いてある名前から成り、値を含みません。
- apply は、GitHub の Environment の承認を受けてから動かします。apply のジョブは、plan のジョブが作った tfplan を S3 から取り、SHA-256 が plan のジョブの出力と一致するときだけ apply します。

## 検討した案

### ローカルからだけ plan と apply をする

手元で AWS のプロファイルを切り替えて動かします。

- 良い点：仕組みを作る手間がなく、値の差分まで見られます。
- 採らなかった理由：誰が、いつ、どの plan を反映したかが残りません。手元の作業ツリーの状態（未 commit の変更、古いブランチ）がそのまま反映され、develop や main のコードと AWS の状態がずれるおそれがあります。

### HCP Terraform で動かす

HashiCorp の HCP Terraform の VCS 連携で動かします。PR の plan は HCP の中で動き、結果へのリンクだけが PR のチェックに付きます。結果を開けるのは、HCP の組織で権限を持つ人だけです。

- 良い点：コードを公開したまま、plan の全文を権限のある人だけに見せられます。公開リポジトリで Terraform を動かす方法として、いちばん標準的です。plan と apply が同じ実行の中にあるので、tfplan を受け渡す仕組みがいりません。
- 採らなかった理由：
  - AWS の権限やログの扱いの大部分を HCP に任せることになり、このプロジェクトで示したい AWS の設計（IAM の信頼ポリシー、権限の分け方、S3 の扱い）が見えにくくなります。
  - ワークスペースの設定は HCP の画面で行い、コードに残りません。
  - 無料プランは、管理するリソースが 500 個まで、同時に動かせる実行が1つです（[HashiCorp](https://developer.hashicorp.com/terraform/cloud-docs/overview)、2026-12-03 に確認）。前の無料プランは 2026-03-31 で終わり、今の方式に移りました（[Scalr](https://scalr.com/learning-center/hcp-terraform-free-tier-is-being-discontinued-what-you-need-to-know)、2026-12-03 に確認）。条件がまた変わるおそれがあります。

### インフラのコードを非公開のリポジトリに分け、plan の全文を PR に出す

Terraform のコードだけを非公開のリポジトリに移し、GitHub Actions で plan の全文を PR のコメントに出します（tfaction や tfcmt などを使う、よく使われるやり方です）。

- 良い点：差分を PR の上で全部見られます。非公開のリポジトリでは、いちばん一般的なやり方です。
- 採らなかった理由：インフラのコードを公開できなくなります。このプロジェクトの目的は、インフラの設計とコードを見せることなので、目的に合いません。

### 出力の一部を伏せて、PR に出す

公開リポジトリのまま、tfcmt のマスク（`TFCMT_MASKS`）などで値を伏せて、plan を PR のコメントに出します。

- 良い点：今の構成のまま、差分を PR の上で見られます。
- 採らなかった理由：伏せられるのは、前もって決めた値と正規表現に当たるものだけです（[tfcmt](https://newreleases.io/project/github/suzuki-shunsuke/tfcmt/release/v4.9.0)）。リソースの ID のように前もって分からない値は伏せられず、漏れたときに気づきにくいです。同じことをする tfmask は、2025-04-17 にアーカイブされています（[tfmask](https://www.github.com/cloudposse-archives/tfmask)）。

## 結果

良くなること：

- 公開リポジトリのまま、plan と apply を CI で動かせます。反映した plan と、その実行の記録が残ります。
- Actions のログと Summary には値が出ないので、公開しても困る情報が漏れません。
- 承認した plan と、反映する内容が一致します（tfplan の SHA-256 の照合）。
- ふだんの反映は、develop と main にマージしたコードから CI で行います。手元からの plan と apply は、CI の土台（OIDC のロールなど）を作るときと、調べるときに使います。

悪くなること：

- 値の差分（何がどの値に変わるか）は、Actions の画面では見られません。S3 のログか、手元の `terraform plan` で見ます。
- OIDC、S3、承認、tfplan の照合の仕組みを、自分で作って保つ必要があります。HCP Terraform なら HCP に任せられる部分です。
- 承認する人と変更を書く人が同じ一人なので、承認は、反映の前にもう一度確かめる手順としてだけ働きます。

チームで運用するなら、次を見直します。

- plan の全文を、承認する人が S3 を開かずに見られるようにすること。HCP Terraform などの、見られる人を絞れる実行環境に移すか、インフラのコードを非公開のリポジトリに分けます。
- 承認する人を、変更を書いた人と別の人にすること。
