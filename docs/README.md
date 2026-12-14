# 文書の目次

作成日：2026-11-25
更新日：2026-12-14

初めて読む場合は [overview.md](overview.md) から読んでください。

## 一覧

| ファイル | 内容 |
|---|---|
| [overview.md](overview.md) | このリポジトリは何か、作る機能と作らない機能 |
| [roadmap.md](roadmap.md) | Step ごとの作業計画と、各 Step の完了条件 |
| [design/architecture.md](design/architecture.md) | AWS 構成の全体像と、論点ごとの方針 |
| [design/step1-app.md](design/step1-app.md) | Step 1 のアプリのモデル、API、画面、仮のログイン |
| [design/step6-attachments.md](design/step6-attachments.md) | Step 6 の添付ファイルのアップロード、検査、サムネイル、失敗の通知 |
| [adr/](adr/README.md) | 設計の判断の記録（ADR） |
| [ideas/](ideas/README.md) | 作るかどうかを決めていない機能の案と下調べ |
| [design/cicd/terraform.md](design/cicd/terraform.md) | Terraform の plan と apply の仕組み（state を S3 に置き、手元から動かす） |
| [design/cicd/app-deploy.md](design/cicd/app-deploy.md) | バックエンドを ECS にデプロイする仕組み（ecspresso、GitHub Actions） |
| [operations/nat-instance-ami.md](operations/nat-instance-ami.md) | NAT インスタンスの AMI の作り方と、NAT インスタンスを作り直す手順 |
| [operations/rds-restore.md](operations/rds-restore.md) | prd の RDS を AWS Backup の復旧ポイントから復元する手順と、試した結果 |
| [operations/slack-alerts.md](operations/slack-alerts.md) | AWS からの通知を Slack のチャンネルに届ける設定と、人が先に行う作業 |
| [operations/terraform-local.md](operations/terraform-local.md) | Terraform を手元から動かす手順（最初の import と、普段の plan と apply） |
| [development/local-setup.md](development/local-setup.md) | 開発者の PC での動かし方と、Makefile の分け方 |
| [development/contributing.md](development/contributing.md) | ブランチの運用、PR とレビュー、人に見せる前の検査 |
| [development/frontend-rules.md](development/frontend-rules.md) | React などの書き方の決まりと、Biome のルールの意図 |
| [development/backend-rules.md](development/backend-rules.md) | Python の書き方の決まりと、ruff のルールの意図 |
| [development/loop-engineering.md](development/loop-engineering.md) | issue から PR までを Claude Code に進めさせる仕組み |

作業が進んだら、`operations/` に監視の Runbook とポストモーテムを足します。

## 用語

| 用語 | 意味 |
|---|---|
| ルーム | チャットの部屋。メンバーだけがメッセージを読み書きできる |
| メンバー | ルームに参加している利用者 |
| メッセージ | ルームに送る文章。添付ファイルを付けられる |
| 添付ファイル | メッセージに付ける画像、動画、PDF |
| サムネイル | チャット欄に表示する、画像や動画を縮小した画像 |
| stg、prd | 検証用の環境と本番用の環境 |
