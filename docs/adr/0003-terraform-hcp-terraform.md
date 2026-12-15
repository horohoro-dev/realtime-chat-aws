# ADR-0003：TerraformのplanとapplyをHCP TerraformのVCS連携で動かす

- 状態：置き換え（[ADR-0010](0010-terraform-local-s3-backend.md)）
- 日付：2026-12-04
- 置き換えるもの：[ADR-0002](0002-terraform-cicd-github-actions.md)

## 背景

[ADR-0002](0002-terraform-cicd-github-actions.md)ではplanとapplyをGitHub Actionsで動かし、Terraformの出力の全文をS3に置くことにしました。公開リポジトリのActionsのログに値を出さないためです。

この形でstgとprdを動かしたところ、次の問題がありました。

- ActionsとPRのコメントには、変わるリソースのアドレスと操作しか出ません。何がどの値に変わるかは、S3のログを開かないと分かりません。承認する前にplanの中身を確かめにくいです。
- applyの結果も同じで、ログを読むにはその環境のAWSの認証情報でS3から取り出す必要があります。
- OIDC、S3のバケット、tfplanのSHA-256の照合、結果の報告のスクリプトを自分で保つ必要があります。

## 決定

HCP TerraformのVCS連携でplanとapplyを動かします。stgで動くことを確かめてから、prdを移します。

| 環境 | 組織 | プロジェクト | ワークスペース | 作業フォルダ | ブランチ |
|---|---|---|---|---|---|
| stg | `horohoro-dev` | `realtime-chat` | `realtime-chat-stg` | `infra/stg` | `develop` |
| prd | `horohoro-dev` | `realtime-chat` | `realtime-chat-prd` | `infra/prd` | `main` |

- 同じリポジトリから出したPRでは、HCP Terraformがspeculative planを動かし、PRのチェックに結果へのリンクを付けます。planの全文はHCPの組織に入っている人だけが見られます。
- 追っているブランチにマージするとplanが動きます。applyはワークスペースで人が「Confirm & Apply」を押してから動きます（Apply MethodはManual apply）。
- runが動くのは作業フォルダと`infra/modules`の下のファイルが変わったときだけです。
- stateはHCP Terraformのワークスペースに置きます。
- AWSにはHCP Terraformの動的な認証情報（dynamic provider credentials）で入ります。ワークスペースが発行するOIDCのトークンでIAMロールを引き受け、アクセスキーは使いません。plan用とapply用のロールを分け、信頼ポリシーでトークンの`sub`の`run_phase`を`plan`と`apply`に限ります。
- 組織とワークスペースの設定は、HCPの画面で行います。設定の内容は設計文書の[TerraformのCI/CD](../design/cicd/terraform.md)に書きます。

## 検討した案

### GitHub ActionsとS3の形を続け、PRに出す内容を増やす

- 良い点：今の仕組みのままです。
- 採らなかった理由：公開リポジトリのPRには値を出せません。値を伏せる方法の問題は、ADR-0002の「出力の一部を伏せて、PRに出す」のとおりです。

### GitHub ActionsからHCP TerraformのAPIで動かす

ワークフローを残し、planとapplyの実行だけをHCP Terraformに任せます（`hashicorp/tfc-workflows-github`）。

- 良い点：きっかけや承認の流れをワークフローで細かく決められます。
- 採らなかった理由：ワークフローを保つ手間が残ります。VCS連携で足りる流れしか使っていません。

### ワークスペースの設定を`tfe` providerでコードに残す

- 良い点：設定がリポジトリに残り、レビューできます。
- 採らなかった理由：作るワークスペースは2つで、設定を変えることは少ないです。`tfe` providerを動かすrootと、そのstateをもう1つ持つ手間に見合いません。

## 結果

良くなること：

- planとapplyの中身を値まで含めてHCPの画面で見られます。PRのチェックからも開けます。
- planとapplyの記録はワークスペースに残ります。
- S3のCIのバケット、tfplanの受け渡しと照合、結果の報告のスクリプト、GitHub Actionsのワークフローが要らなくなります。

悪くなること：

- planとapplyを見られるのはHCPの組織に入っている人だけです。リポジトリを見に来た人は、PRのチェックのリンクを開いても中身を見られません。
- ワークスペースの設定はHCPの画面にあり、コードに残りません。設計文書に書いた内容と、画面の設定がずれるおそれがあります。
- 無料のプランには、管理するリソースの数や同時に動かせるrunの数に上限があります（ADR-0002の「HCP Terraformで動かす」）。上限に近づいたら見直します。
- 承認する人と変更を書く人が同じ一人であることは、ADR-0002と変わりません。
