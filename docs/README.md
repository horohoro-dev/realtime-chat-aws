# 文書の目次

作成日：2026-11-25
更新日：2026-12-16

初めて読む場合は[overview.md](overview.md)から読んでください。

## 一覧

| ファイル | 内容 |
|---|---|
| [overview.md](overview.md) | このリポジトリは何か、作る機能と作らない機能 |
| [roadmap.md](roadmap.md) | Stepごとの作業計画と、各Stepの完了条件 |
| [design/architecture.md](design/architecture.md) | AWS構成の全体像と、論点ごとの方針 |
| [design/choices/](design/choices/README.md) | サービスや道具ごとの、取り入れた理由とメリットとデメリット（ecspressoとlambroll、添付の処理のStep Functions、Cognito、ElastiCache、ECS、CloudFront、CI/CD） |
| [design/step1-app.md](design/step1-app.md) | Step 1のアプリのモデル、API、画面、仮のログイン |
| [design/step6-attachments.md](design/step6-attachments.md) | Step 6の添付ファイルのアップロード、検査、サムネイル、失敗の通知 |
| [design/user-id.md](design/user-id.md) | 利用者のIDと表示名、招待をIDで行うこと、データの移し替え |
| [design/profile.md](design/profile.md) | プロフィールの画面（表示名の変更、IDのコピー、プロフィール画像）の仕様 |
| [adr/](adr/README.md) | 設計の判断の記録（ADR） |
| [ideas/](ideas/README.md) | 作業計画にまだ入れていない機能の案と下調べ。機能ごとのフォルダに、設計とissueの案を置く |
| [design/cicd/terraform.md](design/cicd/terraform.md) | Terraformのplanとapplyの仕組み（stateをS3に置き、手元から動かす） |
| [design/cicd/app-deploy.md](design/cicd/app-deploy.md) | バックエンドをECSにデプロイする仕組み（ecspresso、GitHub Actions） |
| [operations/nat-instance-ami.md](operations/nat-instance-ami.md) | NATインスタンスのAMIの作り方と、NATインスタンスを作り直す手順 |
| [operations/rds-restore.md](operations/rds-restore.md) | prdのRDSをAWS Backupの復旧ポイントから復元する手順と、試した結果 |
| [operations/slack-alerts.md](operations/slack-alerts.md) | AWSからの通知をSlackのチャンネルに届ける設定と、人が先に行う作業 |
| [operations/terraform-local.md](operations/terraform-local.md) | Terraformを手元から動かす手順（最初のimportと、普段のplanとapply） |
| [development/local-setup.md](development/local-setup.md) | 開発者のPCでの動かし方と、Makefileの分け方 |
| [development/contributing.md](development/contributing.md) | ブランチの運用、PRとレビュー、人に見せる前の検査 |
| [development/frontend-rules.md](development/frontend-rules.md) | Reactなどの書き方の決まりと、Biomeのルールの意図 |
| [development/backend-rules.md](development/backend-rules.md) | Pythonの書き方の決まりと、ruffのルールの意図 |
| [development/loop-engineering.md](development/loop-engineering.md) | issueからPRまでをClaude Codeに進めさせる仕組み |

作業が進んだら、`operations/`に監視のRunbookとポストモーテムを足します。

## 用語

| 用語 | 意味 |
|---|---|
| ルーム | チャットの部屋。メンバーだけがメッセージを読み書きできる |
| メンバー | ルームに参加している利用者 |
| メッセージ | ルームに送る文章。添付ファイルを付けられる |
| 添付ファイル | メッセージに付ける画像、動画、PDF |
| サムネイル | チャット欄に表示する、画像や動画を縮小した画像 |
| stg、prd | 検証用の環境と本番用の環境 |
