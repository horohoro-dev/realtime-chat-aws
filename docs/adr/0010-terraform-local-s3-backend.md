# ADR-0010：TerraformのstateをS3に置き、planとapplyを手元から動かす

- 状態：決定
- 日付：2026-12-10
- 置き換えるもの：[ADR-0003](0003-terraform-hcp-terraform.md)

## 背景

2026-12-09にHashiCorpがHCP Terraformの環境で不正アクセスを確認し、サービスを全面停止しました。2026-12-05ごろにCIのシステムで悪意のある活動を検知したことの続報です（[ロードマップ](../roadmap.md)の4章）。

ADR-0003ではplanとapplyをHCP TerraformのVCS連携で動かし、stateもワークスペースに置いていました。HCP Terraformが止まったので、次のことができなくなりました。

- planとapplyを動かすこと
- stateを取り出すこと。2026-12-09より前にstateをダウンロードしていなかった

HCPのstateにはCognitoのアプリのクライアントシークレットが平文で入っていました。HCP用のIAMロールは、AWSの外にあるHCPの発行するトークンだけで、applyの権限（`AdministratorAccess`）を引き受けられる形でした。対応の記録は#274にあります。

## 決定

HCP Terraformはやめ、次のようにします。

- stateはそれぞれの環境のアカウントのS3のバケット（`rc-tfstate-<環境>`）に置きます。ロックはS3のロックファイル（`use_lockfile = true`）で行い、DynamoDBは使いません。
- バケットは人がコンソールで作り、ほかのリソースと一緒にその環境のルート（`infra/stg`、`infra/prd`）にimportします。その後は、そのバケットにstateを置くルート自身が、バケットの設定を管理します。消せないように`prevent_destroy`を付けます。
- HCPが止まったときにあったリソースは、importで新しいstateに取り込みました（#275）。importブロックは空のstateのplanから`scripts/terraform_import/generate_imports.py`が作ります。
- planとapplyは手元から、その環境のアカウントの認証情報で動かします。
- HCP用のIAMロールとHCP TerraformのOIDCプロバイダーは消します。
- Terraformとproviderは2026-12-05より前に公開された今の版（Terraform 1.17.2、lockファイルのprovider）に固定します。

手順は[Terraformを手元から動かす手順](../operations/terraform-local.md)にあります。

## 検討した案

### HCP Terraformの再開を待ち、また使う

- 良い点：ADR-0003の形のままで、PRごとのplan、承認の操作、実行の記録をHCPに任せられます。
- 採らなかった理由：再開の時期が分かりません。再開しても、侵害の範囲が分かるまではapplyの権限をHCPのトークンに預けることになります。stateをHCPに置くと、HCPが止まったときに今回と同じように取り出せなくなります。

### 環境を消して、空のstateから作り直す

- 良い点：importの手間がいりません。
- 採らなかった理由：stateがないので、Terraformでは消せません。百を超えるリソースを手で消すことになり、消し残しは名前がぶつかってapplyを止めるか、課金が続きます。RDSのデータ、Cognitoの利用者がなくなり、Route 53のゾーンを作り直すとネームサーバーが変わります。CloudTrailで調べた結果（#274）、今の環境を作り直す必要はありません。

### GitHub Actionsでplanとapplyを動かし、出力をS3に置く（ADR-0002の形）

- 良い点：手元の認証情報がいらず、実行の記録がワークフローに残ります。
- 採らなかった理由：公開リポジトリのログに値を出せず、planの差分を確かめにくいことは、ADR-0003にした理由のままです。OIDCのロール、S3のバケット、tfplanの照合を作り直す手間もかかります。

## 結果

良くなること：

- 外のサービスが止まっても、Terraformを変える作業を進められます。stateは自分のアカウントにあり、版も残ります。
- planの全文を値まで含めて手元で見られます。
- AWSの外のサービスに、applyの権限を引き受けられるロールを置かずに済みます。

悪くなること：

- planとapplyの記録はどこにも自動では残りません。applyしたらPRに書き残します。
- PRのspeculative planが動きません。PRを作る人が手元でplanを動かして確かめます。
- 手元の認証情報（`AdministratorAccess`）でapplyします。plan用とapply用にロールを分けるADR-0003の形より、権限が広くなります。
- importのときにwrite-onlyの引数で書いたシークレット（Djangoの`SECRET_KEY`、内部向けのトークン）と、Cognitoのアプリのクライアントが作り直されました。
