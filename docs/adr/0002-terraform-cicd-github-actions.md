# ADR-0002：TerraformのplanとapplyをGitHub Actionsで動かし、出力の全文をS3に置く

- 状態：置き換え（[ADR-0003](0003-terraform-hcp-terraform.md)）
- 日付：2026-12-03

## 背景

Terraformのplanとapplyをどこでどう動かすかを決める必要があります。

- このリポジトリは公開されています。GitHub ActionsのログとJob Summaryは誰でも読めます。見られる人を絞る設定はありません。
- planとapplyの出力には、リソースのID、ARN、設定の値が入ります。`sensitive = true`を付けても伏せられるのはCLIの出力の一部だけで、stateとplanファイル（tfplan）には値が残ります（[HashiCorp](https://developer.hashicorp.com/terraform/language/manage-sensitive-data)）。
- 作っているのは一人です。レビューや承認をする人も同じ一人です。
- 環境はstgとprdの2つで、それぞれ別のAWSアカウントにあります。

## 決定

GitHub Actionsでplanとapplyを動かし、Terraformの出力の全文はActionsの外のS3に置きます。仕組みの詳細は[TerraformのCI/CD](../design/cicd/terraform.md)にあります。

- AWSにはGitHub ActionsのOIDCで入ります。アクセスキーは使いません。plan用とapply用のロールを分けます。
- `terraform init`、`plan`、`apply`の出力はすべて環境ごとのS3のバケットに置きます。
- Actionsに出すのは、planの件数の行と、変わるリソースのアドレスと操作（作る、変える、消すなど）の一覧だけにします。一覧はJob Summaryに出します。アドレスはコードに書いてある名前から成り、値を含みません。
- applyはGitHubのEnvironmentの承認を受けてから動かします。applyのジョブはplanのジョブが作ったtfplanをS3から取り、SHA-256がplanのジョブの出力と一致するときだけapplyします。

## 検討した案

### ローカルからだけplanとapplyをする

手元でAWSのプロファイルを切り替えて動かします。

- 良い点：仕組みを作る手間がなく、値の差分まで見られます。
- 採らなかった理由：誰が、いつ、どのplanを反映したかが残りません。手元の作業ツリーの状態（未commitの変更、古いブランチ）がそのまま反映され、developやmainのコードとAWSの状態がずれるおそれがあります。

### HCP Terraformで動かす

HashiCorpのHCP TerraformのVCS連携で動かします。PRのplanはHCPの中で動き、結果へのリンクだけがPRのチェックに付きます。結果を開けるのはHCPの組織で権限を持つ人だけです。

- 良い点：コードを公開したまま、planの全文を権限のある人だけに見せられます。公開リポジトリでTerraformを動かす方法として、いちばん標準的です。planとapplyが同じ実行の中にあるので、tfplanを受け渡す仕組みがいりません。
- 採らなかった理由：
  - AWSの権限やログの扱いの大部分をHCPに任せることになり、このプロジェクトで示したいAWSの設計（IAMの信頼ポリシー、権限の分け方、S3の扱い）が見えにくくなります。
  - ワークスペースの設定はHCPの画面で行い、コードに残りません。
  - 無料プランでは管理するリソースが500個まで、同時に動かせる実行が1つです（[HashiCorp](https://developer.hashicorp.com/terraform/cloud-docs/overview)、2026-12-03に確認）。前の無料プランは2026-03-31で終わり、今の方式に移りました（[Scalr](https://scalr.com/learning-center/hcp-terraform-free-tier-is-being-discontinued-what-you-need-to-know)、2026-12-03に確認）。条件がまた変わるおそれがあります。

### インフラのコードを非公開のリポジトリに分け、planの全文をPRに出す

Terraformのコードだけを非公開のリポジトリに移し、GitHub Actionsでplanの全文をPRのコメントに出します（tfactionやtfcmtなどを使う、よく使われるやり方です）。

- 良い点：差分をPRの上で全部見られます。非公開のリポジトリでは、いちばん一般的なやり方です。
- 採らなかった理由：インフラのコードを公開できなくなります。このプロジェクトの目的はインフラの設計とコードを見せることなので、目的に合いません。

### 出力の一部を伏せて、PRに出す

公開リポジトリのまま、tfcmtのマスク（`TFCMT_MASKS`）などで値を伏せて、planをPRのコメントに出します。

- 良い点：今の構成のまま、差分をPRの上で見られます。
- 採らなかった理由：伏せられるのは前もって決めた値と正規表現に当たるものだけです（[tfcmt](https://newreleases.io/project/github/suzuki-shunsuke/tfcmt/release/v4.9.0)）。リソースのIDのように前もって分からない値は伏せられず、漏れたときに気づきにくいです。同じことをするtfmaskは2025-04-17にアーカイブされています（[tfmask](https://www.github.com/cloudposse-archives/tfmask)）。

## 結果

良くなること：

- 公開リポジトリのまま、planとapplyをCIで動かせます。反映したplanと、その実行の記録が残ります。
- ActionsのログとSummaryには値が出ないので、公開しても困る情報が漏れません。
- 承認したplanと、反映する内容が一致します（tfplanのSHA-256の照合）。
- ふだんの反映はdevelopとmainにマージしたコードからCIで行います。手元からのplanとapplyはCIの土台（OIDCのロールなど）を作るときと、調べるときに使います。

悪くなること：

- 値の差分（何がどの値に変わるか）は、Actionsの画面では見られません。S3のログか、手元の`terraform plan`で見ます。
- OIDC、S3、承認、tfplanの照合の仕組みを自分で作って保つ必要があります。HCP TerraformならHCPに任せられる部分です。
- 承認する人と変更を書く人が同じ一人なので、承認は反映の前にもう一度確かめる手順としてだけ働きます。

チームで運用するなら、次を見直します。

- planの全文を承認する人がS3を開かずに見られるようにすること。HCP Terraformなどの、見られる人を絞れる実行環境に移すか、インフラのコードを非公開のリポジトリに分けます。
- 承認する人を、変更を書いた人と別の人にすること。
