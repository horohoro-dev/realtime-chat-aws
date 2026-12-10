# ADR-0010 HCP Terraform が使えない間、state を S3 に置き、plan と apply を手元から動かす

- 状態：決定
- 日付：2026-12-10
- 関係するもの：[ADR-0003](0003-terraform-hcp-terraform.md)（置き換えない。HCP Terraform が使えない間の例外）

## 背景

2026-12-09 に、HashiCorp が HCP Terraform の環境で不正アクセスを確認し、サービスを全面停止しました。2026-12-05 ごろに CI のシステムで悪意のある活動を検知したことの続報です（[ロードマップ](../roadmap.md)の4章）。

ADR-0003 では、plan と apply を HCP Terraform の VCS 連携で動かし、state もワークスペースに置いていました。HCP Terraform が止まっているので、次のことができません。

- plan と apply を動かすこと
- state を取り出すこと。2026-12-09 より前に state をダウンロードしていなかった

再開の時期は分かりません。Terraform を変える作業（ロードマップの4章の表）が止まったままになります。

対応の記録と、HCP 用の IAM ロールを止めたことは #274 にあります。

## 決定

HCP Terraform が使えない間、次のようにします。

- state は、それぞれの環境のアカウントの S3 のバケット（`horohoro-dev-rc-tfstate-<環境>`）に置きます。ロックは S3 のロックファイル（`use_lockfile = true`）で行い、DynamoDB は使いません。
- バケットは人がコンソールで作り、ほかのリソースと一緒に、その環境のルート（`infra/stg`、`infra/prd`）に import します。その後は、そのバケットに state を置くルート自身が、バケットの設定を管理します。消せないように `prevent_destroy` を付けます。
- 今あるリソースは、import で新しい state に取り込みます。import ブロックは、空の state の plan から `scripts/terraform_import/generate_imports.py` が作ります。
- plan と apply は、手元から、その環境のアカウントの IAM Identity Center の認証情報で動かします。
- Terraform と provider は、2026-12-05 より前に公開された今の版（Terraform 1.17.2、lock ファイルの provider）に固定します。

手順は [Terraform を手元から動かす手順](../operations/terraform-local.md) にあります。

## 検討した案

### HCP Terraform の再開を待つ

- 良い点：作業がいらず、ADR-0003 の形のままです。
- 採らなかった理由：再開の時期が分かりません。再開しても、侵害の調査の結果によっては、使い続けられるか分かりません。

### 環境を消して、空の state から作り直す

- 良い点：import の手間がいりません。
- 採らなかった理由：state がないので、Terraform では消せません。百を超えるリソースを手で消すことになり、消し残しは名前がぶつかって apply を止めるか、課金が続きます。RDS のデータ、Cognito の利用者がなくなり、Route 53 のゾーンを作り直すとネームサーバーが変わります。CloudTrail で調べた結果（#274）、今の環境を作り直す必要はありません。

### GitHub Actions で plan と apply を動かし、出力を S3 に置く（ADR-0002 の形）

- 良い点：手元の認証情報がいらず、実行の記録がワークフローに残ります。
- 採らなかった理由：公開リポジトリのログに値を出せず、plan の差分を確かめにくいことは、ADR-0003 にした理由のままです。OIDC のロール、S3 のバケット、tfplan の照合を作り直す手間もかかります。

## 結果

良くなること：

- HCP Terraform が止まっていても、Terraform を変える作業を進められます。
- plan の全文を、値まで含めて手元で見られます。

悪くなること：

- plan と apply の記録が、どこにも自動では残りません。apply したら PR に書き残します。
- PR の speculative plan が動きません。PR を作る人が手元で plan を動かして確かめます。
- 手元の認証情報（`AdministratorAccess`）で apply します。ADR-0003 の、plan 用と apply 用にロールを分ける形より、権限が広くなります。
- import のときに、write-only の引数で書いたシークレット（Django の `SECRET_KEY`、内部向けのトークン）の値が作り直されます。

HCP Terraform を使い続けるかは、HashiCorp の調査の結果を見てから #274 で決めます。使い続けるなら、S3 の state をワークスペースに移し、この ADR を「終了」にします。
