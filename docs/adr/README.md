# ADR（設計の判断の記録）

ADR（Architecture Decision Record）は、構成や技術を選んだ理由を、1件の判断につき1つのファイルに残すものです。決めた内容だけでなく、背景、検討したほかの案、決めたことで生じる影響を書きます。

## 一覧

| 番号 | 題名 | 状態 |
|---|---|---|
| [0001](0001-realtime-websocket-elasticache.md) | リアルタイム通信を ECS 上の WebSocket と ElastiCache で行う | 決定 |
| [0002](0002-terraform-cicd-github-actions.md) | Terraform の plan と apply を GitHub Actions で動かし、出力の全文を S3 に置く | 置き換え（0003） |
| [0003](0003-terraform-hcp-terraform.md) | Terraform の plan と apply を HCP Terraform の VCS 連携で動かす | 置き換え（0010） |
| [0004](0004-prd-rds-multi-az-instance.md) | prd の RDS をマルチ AZ 配置（インスタンス）にする | 決定 |
| [0005](0005-alb-cloudfront-vpc-origin.md) | ALB を内部向けにし、CloudFront の VPC オリジンからだけ受ける | 決定 |
| [0006](0006-waf-cloudfront-managed-rules.md) | WAF を CloudFront にだけ付け、AWS のマネージドルールと IP ごとの回数の制限で守る | 決定 |
| [0007](0007-websocket-elasticache-serverless.md) | WebSocket を gunicorn と uvicorn で受け、配信に ElastiCache Serverless を時間外も動かしたまま使う | 決定 |
| [0008](0008-deploy-db-check-and-rollback.md) | デプロイの後に DB への接続を確かめ、だめなら確かめ済みの版に戻す | 決定 |
| [0009](0009-attachment-processing-step-functions.md) | 添付ファイルの処理を、メッセージごとの Step Functions の実行で行う | 提案 |
| [0010](0010-terraform-local-s3-backend.md) | Terraform の state を S3 に置き、plan と apply を手元から動かす | 決定 |
| [0011](0011-voice-input-transcribe-streaming.md) | 音声の入力を、Amazon Transcribe のストリーミングで文字にする | 提案 |

## 書き方

- ファイル名は `<4桁の番号>-<英語の短い名前>.md` にします。
- 見出しは「背景」「決定」「検討した案」「結果」の4つにします。
- 決定を変えるときは、元の ADR を書き換えずに新しい ADR を作り、元の ADR の状態を「置き換え（ADR-xxxx）」にします。
