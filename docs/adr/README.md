# ADR（設計の判断の記録）

ADR（Architecture Decision Record）は、構成や技術を選んだ理由を1件の判断につき1つのファイルに残すものです。決めた内容だけでなく、背景、検討したほかの案、決めたことで生じる影響を書きます。

## 一覧

| 番号 | 題名 | 状態 |
|---|---|---|
| [0001](0001-realtime-websocket-elasticache.md) | リアルタイム通信をECS上のWebSocketとElastiCacheで行う | 決定 |
| [0002](0002-terraform-cicd-github-actions.md) | TerraformのplanとapplyをGitHub Actionsで動かし、出力の全文をS3に置く | 置き換え（0003） |
| [0003](0003-terraform-hcp-terraform.md) | TerraformのplanとapplyをHCP TerraformのVCS連携で動かす | 置き換え（0010） |
| [0004](0004-prd-rds-multi-az-instance.md) | prdのRDSをマルチAZ配置（インスタンス）にする | 決定 |
| [0005](0005-alb-cloudfront-vpc-origin.md) | ALBを内部向けにし、CloudFrontのVPCオリジンからだけ受ける | 決定 |
| [0006](0006-waf-cloudfront-managed-rules.md) | WAFをCloudFrontにだけ付け、AWSのマネージドルールとIPごとの回数の制限で守る | 決定 |
| [0007](0007-websocket-elasticache-serverless.md) | WebSocketをgunicornとuvicornで受け、配信にElastiCache Serverlessを時間外も動かしたまま使う | 決定 |
| [0008](0008-deploy-db-check-and-rollback.md) | デプロイの後にDBへの接続を確かめ、だめなら確かめ済みの版に戻す | 決定 |
| [0009](0009-attachment-processing-step-functions.md) | 添付ファイルの処理を、添付ごとのStep Functionsの実行で行う | 決定 |
| [0010](0010-terraform-local-s3-backend.md) | TerraformのstateをS3に置き、planとapplyを手元から動かす | 決定 |
| [0011](0011-user-public-id-display-name.md) | 利用者にサーバーがIDを振り、変えられる表示名を別に持つ | 決定 |
| [0012](0012-avatar-without-step-functions.md) | プロフィール画像の処理を、Step Functionsを使わず、APIからLambdaを直接呼んで行う | 決定 |
| [0013](0013-lambda-functions-with-lambroll.md) | Lambdaの関数をlambrollで作って更新し、呼び出し側は別名currentで呼ぶ | 決定 |

## 書き方

- ファイル名は`<4桁の番号>-<英語の短い名前>.md`にします。
- 見出しは「背景」「決定」「検討した案」「結果」の4つにします。
- 決定を変えるときは、元のADRを書き換えずに新しいADRを作り、元のADRの状態を「置き換え（ADR-xxxx）」にします。
