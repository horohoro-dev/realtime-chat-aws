# ADR-0003 Terraform の plan と apply を HCP Terraform の VCS 連携で動かす

- 状態：置き換え（[ADR-0010](0010-terraform-local-s3-backend.md)）
- 日付：2026-12-04
- 置き換えるもの：[ADR-0002](0002-terraform-cicd-github-actions.md)

## 背景

[ADR-0002](0002-terraform-cicd-github-actions.md) では、plan と apply を GitHub Actions で動かし、Terraform の出力の全文を S3 に置くことにしました。公開リポジトリの Actions のログに値を出さないためです。

この形で stg と prd を動かしたところ、次の問題がありました。

- Actions と PR のコメントには、変わるリソースのアドレスと操作しか出ません。何がどの値に変わるかは、S3 のログを開かないと分かりません。承認する前に、plan の中身を確かめにくいです。
- apply の結果も同じで、ログを読むには、その環境の AWS の認証情報で S3 から取り出す必要があります。
- OIDC、S3 のバケット、tfplan の SHA-256 の照合、結果の報告のスクリプトを、自分で保つ必要があります。

## 決定

HCP Terraform の VCS 連携で plan と apply を動かします。stg で動くことを確かめてから、prd を移します。

| 環境 | 組織 | プロジェクト | ワークスペース | 作業フォルダ | ブランチ |
|---|---|---|---|---|---|
| stg | `horohoro-dev` | `realtime-chat` | `realtime-chat-stg` | `infra/stg` | `develop` |
| prd | `horohoro-dev` | `realtime-chat` | `realtime-chat-prd` | `infra/prd` | `main` |

- 同じリポジトリから出した PR では、HCP Terraform が speculative plan を動かし、PR のチェックに結果へのリンクを付けます。plan の全文は、HCP の組織に入っている人だけが見られます。
- 追っているブランチにマージすると plan が動きます。apply は、ワークスペースで人が「Confirm & Apply」を押してから動きます（Apply Method は Manual apply）。
- run が動くのは、作業フォルダと `infra/modules` の下のファイルが変わったときだけです。
- state は HCP Terraform のワークスペースに置きます。
- AWS には、HCP Terraform の動的な認証情報（dynamic provider credentials）で入ります。ワークスペースが発行する OIDC のトークンで IAM ロールを引き受け、アクセスキーは使いません。plan 用と apply 用のロールを分け、信頼ポリシーでトークンの `sub` の `run_phase` を `plan` と `apply` に限ります。
- 組織とワークスペースの設定は、HCP の画面で行います。設定の内容は、設計文書の [Terraform の CI/CD](../design/cicd/terraform.md) に書きます。

## 検討した案

### GitHub Actions と S3 の形を続け、PR に出す内容を増やす

- 良い点：今の仕組みのままです。
- 採らなかった理由：公開リポジトリの PR には値を出せません。値を伏せる方法の問題は、ADR-0002 の「出力の一部を伏せて、PR に出す」のとおりです。

### GitHub Actions から HCP Terraform の API で動かす

ワークフローを残し、plan と apply の実行だけを HCP Terraform に任せます（`hashicorp/tfc-workflows-github`）。

- 良い点：きっかけや承認の流れを、ワークフローで細かく決められます。
- 採らなかった理由：ワークフローを保つ手間が残ります。VCS 連携で足りる流れしか使っていません。

### ワークスペースの設定を `tfe` provider でコードに残す

- 良い点：設定がリポジトリに残り、レビューできます。
- 採らなかった理由：作るワークスペースは2つで、設定を変えることは少ないです。`tfe` provider を動かす root と、その state をもう1つ持つ手間に見合いません。

## 結果

良くなること：

- plan と apply の中身を、値まで含めて HCP の画面で見られます。PR のチェックからも開けます。
- plan と apply の記録が、ワークスペースに残ります。
- S3 の CI のバケット、tfplan の受け渡しと照合、結果の報告のスクリプト、GitHub Actions のワークフローが要らなくなります。

悪くなること：

- plan と apply を見られるのは、HCP の組織に入っている人だけです。リポジトリを見に来た人は、PR のチェックのリンクを開いても中身を見られません。
- ワークスペースの設定は HCP の画面にあり、コードに残りません。設計文書に書いた内容と、画面の設定がずれるおそれがあります。
- 無料のプランには、管理するリソースの数や同時に動かせる run の数に上限があります（ADR-0002 の「HCP Terraform で動かす」）。上限に近づいたら見直します。
- 承認する人と変更を書く人が同じ一人であることは、ADR-0002 と変わりません。
