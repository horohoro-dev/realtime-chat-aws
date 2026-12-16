# realtime-chat-aws

作成日：2026-11-25
更新日：2026-12-16

メッセージや画像、動画、PDFを送り合えるチャットサービスを、AWS上に本番環境と検証環境の2つで動かしているリポジトリです。主題はインフラ、CI/CD、セキュリティ、運用で、フロントエンドとバックエンドは最小限にしています。

## 構成図

図は本番環境の構成です。

![AWSの構成図（本番環境）](docs/drawio/01_aws_realtime_chat/aws-overview.svg)

## 構成のポイント

- インターネットからの入口はCloudFrontだけにし、WAFを付けています。ALBは公開せず、CloudFrontからのリクエストだけを受けます。
- チャットのメッセージはWebSocketで届けます。アプリのタスクが複数あっても全員に届くように、タスクの間の配信にElastiCacheを使っています。
- 添付ファイルは、GuardDutyのマルウェア検査を通ったものだけをStep FunctionsとLambdaで表示用に変換します。動画の圧縮のような重い処理をアプリの外に出すことで、チャットの応答を遅くせず、複数の添付も同時に処理できます（[詳しく](docs/design/choices/attachments-step-functions.md)）。処理に失敗するとSlackに通知が来ます。
- 本番環境はアプリ（ECS）とデータベース（RDS）を2つのAZ（アベイラビリティーゾーン。互いに離れた場所にあるデータセンターの群）に置き、片方が止まっても動き続けるようにしています。
- 使わない時間帯（3:00〜12:00）はアプリとデータベースを自動で止めて、費用を抑えています。

構成や技術を選んだ理由と、比べたほかの案は[ADR（設計の判断の記録）](docs/adr/README.md)に1件ずつ残しています。

## CI/CD

- PRを出すと、lint、テスト、E2Eテスト、Trivyでの脆弱性の検査が動きます。
- 検査もデプロイも、変更のあったファイルに関係するものだけを動かし、待ち時間を減らしています。文書だけを変えたPRでは、テストは動きません（[詳しく](docs/design/choices/cicd.md)）。
- developにマージすると検証環境に自動でデプロイし、mainにマージすると承認の後に本番環境にデプロイします。本番環境には、検証環境で動作を確かめたものと同じコンテナイメージを使います。
- デプロイの後にデータベースへの接続を確かめ、失敗したら前の版に戻します。
- GitHub ActionsからAWSへは一時的な権限（OIDC）で接続し、アクセスキーを保存していません。

## 今後の課題

- 監視とアラート（CloudWatchのアラームとSlackへの通知）を作っている途中です。
- SLO（サービスの品質の目標値）を決め、わざと障害を起こして対応を記録する試験はこれからです。
- ログとセキュリティの検知の結果を集める専用のAWSアカウントを、アカウントの数の上限のためにまだ作れていません。

## 使った技術

| 種類 | 使うもの |
|---|---|
| インフラ | AWS、Terraform、ecspresso、lambroll |
| CI/CD | GitHub Actions、Trivy |
| バックエンド | Python、Django、Django Channels |
| フロントエンド | TypeScript、React、Vite |

## 詳しい文書

- [構成の全体像](docs/design/architecture.md)
- [サービスや道具を選んだ理由](docs/design/choices/README.md)
- [作業計画](docs/roadmap.md)
- [issueからPRまでをClaude Codeに進めさせる開発の仕組み](docs/development/loop-engineering.md)

## ライセンス

- コードと文書は[MIT](LICENSE)です。
- ほかのリポジトリから取り込んだファイルは、それぞれ元のライセンスのままです。場所とライセンスは[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)にあります。
