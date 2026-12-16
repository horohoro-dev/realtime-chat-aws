# 作業計画

作成日：2026-11-25

## 1. 進め方

大きく4つの段階に分けます。

1. アプリの最小限を作る（Step 0〜1）
2. CI/CDとインフラの土台を作り、AWSで動かす（Step 2〜4）
3. 機能を1つ足すたびにインフラも変える（Step 5〜6）
4. 運用を作り込み、見せる資料を仕上げる（Step 7〜9）

各Stepは「完了条件」を満たしたら次に進みます。完了条件はREADMEと文書で説明できる形になっているかを基準にしています。

各Stepの期間は決めず、見積もりもしません。

## 2. Stepの一覧

| Step | 内容 | インフラの変化 |
|---|---|---|
| 0 | リポジトリの準備 | なし |
| 1 | アプリの最小限（ローカルで動く） | なし（docker compose） |
| 2 | CI | なし（GitHub Actions） |
| 3 | stg環境の構築とCD | VPC、NAT、ECS、ALB、RDS、CloudFront、S3、Cognito |
| 4 | prd環境とセキュリティの土台 | マルチAZ、WAF、バックアップ、監査 |
| 5 | リアルタイム化 | ElastiCache、ALBのWebSocket |
| 6 | 添付ファイル | S3、GuardDuty、EventBridge、Step Functions、Lambda |
| 7 | 監視と通知 | CloudWatch、SNS、Slack |
| 8 | SLOと障害の試験 | AWS FIS |
| 9 | 仕上げ | なし |

## 3. 各Stepの中身

### Step 0：リポジトリの準備

- Makefile、CI、Claude Codeの設定を用意します。
- README、CLAUDE.md、INDEX.mdを書きます。
- 設計の詳しい仕様とADRは使うStepで書きます。

完了条件：`make lint`と`make test`が通る。

### Step 1：アプリの最小限

- DjangoとViteの公式の雛形から`backend/`と`frontend/`を作り、lintの設定（Ruff、Biome、TypeScript）を入れます。
- ルームの作成と一覧、メンバーの招待、ルームの中でのメッセージの送受信（数秒ごとのポーリング）
- ローカルでは仮のログイン（Djangoの管理用ユーザー）で済ませます
- 画面は3つ：ルームの一覧、ルームの作成、チャット
- 作り込まないこと：画面の装飾、検索、既読、通知、編集と削除

完了条件：ローカルで2つのブラウザから同じルームにメッセージを送り合える。テストがある。

### Step 2：CI

- lint、型検査、テスト、ビルドをMatrixで並列に動かす
- TrivyとDependabotの脆弱性検査。結果をActionsのArtifactに残す
- コンテナイメージのビルドの検査
- Terraformの整形（`terraform fmt -check`）とtflintの検査（[TerraformのCI/CD](design/cicd/terraform.md)の6章）

完了条件：PRを出すと全検査が動き、必須チェックが通らないとマージできない。

### Step 3：stg環境とCD

- AWS Organizationsと5つのアカウント、SCP、IAM Identity Center、組織のCloudTrail
- Terraformの土台（当時はHCP TerraformのワークスペースとOIDCのIAMロール。今はS3のstateと手元からのapply。[ADR-0010](adr/0010-terraform-local-s3-backend.md)）
- VPC、NATインスタンス、ECS on Fargate、ALB、RDS、CloudFrontとS3（画面の配信）、Cognito、Route 53とACM
- CD：develop向けのPRでstgのterraform plan、developへのマージの後にstgのapply（[TerraformのCI/CD](design/cicd/terraform.md)）
- 夜間と休日の停止

完了条件：stgのドメインでCognitoでログインし、チャットができる。インフラの変更がPRからplanとapplyまで流れる。

### Step 4：prd環境とセキュリティの土台

- prd環境。同じモジュールを設定値だけ変えて使う
- マルチAZ（ECS、NATインスタンス。RDSをマルチAZにするかはStep 4の前に決める）
- WAF、AWS Backup、CloudTrail、GuardDuty、Security Hub
- CD：main向けのPRでprdのterraform plan、mainへのマージの後にprdのapply（[TerraformのCI/CD](design/cicd/terraform.md)）

完了条件：prdで動く。バックアップから復元を1回試し、手順をRunbookに書いた。

### Step 5：リアルタイム化

- Django ChannelsとWebSocket。ポーリングをやめる
- ElastiCache（Valkey）。ECSのタスクが2つ以上でもメッセージが届く
- ElastiCacheはServerlessにし、夜間と休日も動かしたままにする（[ADR-0007](adr/0007-websocket-elasticache-serverless.md)）

完了条件：prdで別々のタスクにつながった2人の間でメッセージが即時に届く。

### Step 6：添付ファイル

- ブラウザからS3への直接のアップロード（署名付きURL）
- GuardDutyのマルウェア検査
- Step Functions：添付ごとに1つの実行で、検査の結果と種類で分岐し、失敗したら再試行と通知
- Lambda：画像の縮小、動画の圧縮とサムネイル、PDFの1ページ目の画像化
- 失敗の通知：Step Functionsの実行の失敗をEventBridge、SNS、Amazon Q Developer in chat applicationsでSlackに送る
- 画面にサムネイルを表示
- ADR：Step Functionsを選んだ理由

完了条件：画像、動画、PDFを同時に添付でき、サムネイルが表示される。わざと壊れたファイルを送るとSlackに通知が来る。

確かめ方：prdの画面で、画像、動画、PDFを1つのメッセージに添付して送り、別のブラウザでもサムネイルが出ることを見る。拡張子を`.png`にしたテキストのファイルを送り、送った本人の画面でアイコンが ✕ になり、prd用のSlackのチャンネルに実行の失敗の通知が来ることを見る。結果は#230に書く。

### Step 7：監視と通知

- CloudWatchのダッシュボード、アラーム、ログ
- SNS → Slack
- 分散トレース（X-Rayなど。要検討）

完了条件：アラームの一覧と、各アラームが鳴ったときの対応がRunbookにある。

### Step 8：SLOと障害の試験

- SLOとその根拠を決める
- AWS FISでECSのタスクの停止とAZの障害を再現する
- ポストモーテムとRunbookを書く

完了条件：障害を2件以上起こし、検知、対応、振り返りの記録が残っている。

### Step 9：仕上げ

- 構成図（画像）、README、月額の費用、今後の課題

完了条件：READMEを1分読めば、何を、なぜ、どう作ったかが分かる。

## 4. 保留している作業

次の作業はStep 6に進むときに残したものです。Step 6以降の作業はこれらを前提にしません。

| 作業 | Step | 保留の理由 | 再開する条件 |
|---|---|---|---|
| 組織のCloudTrail、GuardDuty、Security Hub（#167） | 3、4 | securityとlog-archiveのアカウントを作れない。組織のアカウントの数が上限に達している（閉鎖したdevのアカウントも、閉鎖から90日は数に入る）。上限の引き上げの申請はまだ返事がない | 申請が通る、閉鎖したdevのアカウントが数から外れる、または使っていないidentityのアカウントをsecurityとlog-archiveを兼ねるアカウントにすると決める |
| バックアップからの復元の試験（#166） | 4 | 最初のバックアップがまだできていない（毎日19:00に始まる） | バックアップが1つできたら、`docs/operations/rds-restore.md`の手順で人が試し、結果を書く |
| WAFのsqliのルールを「止める」に変える（#196） | 4 | stgで数日使い、WAFのログ（`aws-waf-logs-rc-stg`）に普通のメッセージの誤検知がないかを見てから決める | ログを見て、誤検知がないと確かめる |
| WAFのrate-limitの根拠を直す | 4 | `infra/stg/variables.tf`と`infra/prd/variables.tf`のコメントが、画面が3秒ごとにメッセージを取り直す前提のまま。Step 5でポーリングをやめた。上限の値を見直す判断が要る | #196と一緒にWAFを見直すとき |
| デプロイの後のWebSocketのつなぎ直しの確認 | 5 | Step 5の完了条件には入らない。画面を開いたままデプロイする機会を待つ | 次にdeploy-stgかdeploy-prdを動かすとき |

### HashiCorpのCIの侵害への対応

2026-12-05にHashiCorpのCIが侵害され、リリースの署名鍵とTerraform Registryの同期のトークンが流出した疑いがあります（[HCSEC-2026-64](https://discuss.hashicorp.com/t/hcsec-2026-64-security-update-regarding-hashicorp-ci-systems/78844)）。盗まれた鍵で正規の署名を付けた、改ざんされた新しいリリースが出るおそれがあります。2026-12-09にはHCP Terraformの環境への不正アクセスが確認され、HCP Terraformが全面停止しました。

HCP Terraformはやめ、stateをS3に置いてplanとapplyを手元から動かす形にしました（[ADR-0010](adr/0010-terraform-local-s3-backend.md)、#274、#275）。stgとprdのimportは2026-12-10に終え、Terraformを動かす作業は再開しています。

- Terraformとproviderは2026-12-05より前に公開された今の版のまま使います。`hashicorp/aws` 6.44.0と`hashicorp/random` 3.8.1は`.terraform.lock.hcl`で、Terraform 1.17.2は`infra/.terraform-version`と`mise.toml`で固定しています
- 版を上げるのは、HashiCorpが調査と署名の資格情報の入れ替えを終えたと公式に発表した後にします。上げるときは新しい版を公式の告知と照らして確かめます
- DependabotにTerraformのproviderを足すのも、新しい版を確かめられるようになってからにします

## 5. 余力があればやること

- IDと表示名（サーバーが振るIDと、変えられる表示名に分け、招待をIDで行う。#308、#309。設計は[design/user-id.md](design/user-id.md)）
- プロフィールの画面とアイコン画像（Step 6のS3とGuardDutyを使う。#315〜#318、#339。2026-12-16にstgとprdで確かめた（#319）。設計は[design/profile.md](design/profile.md)）

作業計画にまだ入れていない機能の案は、[ideas/](ideas/README.md)にあります。
