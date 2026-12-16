# realtime-chat-aws

作成日：2026-11-25
更新日：2026-12-16

ルーム（チャットの部屋）の中でメッセージや画像、動画、PDFを送り合えるチャットサービスを、AWS上にstgとprdの2つの環境で動かしているリポジトリです。主題はインフラ、CI/CD、セキュリティ、運用で、フロントエンドとバックエンドはインフラの上で動かすための最小限にしています。機能を足したのは、その機能でインフラの構成が変わるとき（WebSocketでのリアルタイム通信、添付ファイルの処理）だけです。

## 構成図

図はprdの構成です。stgも同じTerraformのモジュールで作り、ECSのタスクとNATインスタンスを1aに1つずつ置き、RDSをシングルAZにしています。

![AWSの構成図（prd）](docs/drawio/01_aws_realtime_chat/aws-overview.svg)

元の図は[aws-overview.drawio](docs/drawio/01_aws_realtime_chat/aws-overview.drawio)で、draw.ioで編集できます。

リクエストの流れは次のとおりです。

- 画面のファイルはCloudFrontがS3から返します。`/api/*`と`/ws/*`はCloudFrontから内部向けのALBに送り、ECS on FargateのDjangoが受けます。ALBはCloudFrontのVPCオリジンからだけ受けるので、WAFを通らずにALBに届く道はありません。
- メッセージはRDS for PostgreSQLに保存します。保存した後、ElastiCache Serverless（Valkey）のPub/Subを通して、ほかのECSのタスクにつながっている利用者にもWebSocketで届けます。
- 添付ファイルはブラウザから署名付きURLでS3に直接アップロードします。GuardDutyのマルウェア検査を通ったファイルだけを、Step FunctionsとLambdaで表示用の画像や動画、サムネイルに変換します。処理に失敗するとSNSとAmazon Q Developer in chat applications（AWSの通知をSlackに送るサービス）を通してSlackに通知が来ます。
- ECSのタスクとRDSとElastiCacheはプライベートサブネットに置き、外への通信はNATインスタンスが中継します。

文章での説明と論点ごとの方針は[docs/design/architecture.md](docs/design/architecture.md)にあります。

## 設計で決めたこと

構成や技術を選んだ理由は、ADR（Architecture Decision Record、設計の判断の記録）に1件ずつ残しています。一覧は[docs/adr/README.md](docs/adr/README.md)にあります。主なものは次のとおりです。

| 判断 | ADR |
|---|---|
| リアルタイム通信はAPI Gatewayを使わず、ECS上のDjango ChannelsでWebSocketを受け、タスクの間の配信にElastiCacheを使う | [0001](docs/adr/0001-realtime-websocket-elasticache.md)、[0007](docs/adr/0007-websocket-elasticache-serverless.md) |
| prdのRDSはマルチAZ配置（インスタンス、待機は1台）にする。マルチAZ DBクラスターは3台分の料金がかかり、読み込みに使える待機も要らないので採らない | [0004](docs/adr/0004-prd-rds-multi-az-instance.md) |
| ALBを内部向けにし、CloudFrontのVPCオリジンからだけ受ける。ALBのパブリックIPv4の料金もなくなる | [0005](docs/adr/0005-alb-cloudfront-vpc-origin.md) |
| WAFはCloudFrontにだけ付け、AWSのマネージドルールとIPごとの回数の制限で守る | [0006](docs/adr/0006-waf-cloudfront-managed-rules.md) |
| デプロイの後にDBへの接続を確かめ、失敗したら確かめ済みの版に戻す | [0008](docs/adr/0008-deploy-db-check-and-rollback.md) |
| 添付ファイルの処理は、添付ごとに1回のStep Functionsの実行で行う。分岐と再試行と失敗の扱いをコードでなく定義に書ける | [0009](docs/adr/0009-attachment-processing-step-functions.md) |
| TerraformのstateはS3に置き、planとapplyは手元から動かす | [0010](docs/adr/0010-terraform-local-s3-backend.md) |

サービスや道具ごとに、取り入れた理由と引き換えにしたことをまとめた文書も[docs/design/choices/](docs/design/choices/README.md)にあります。ECS、ElastiCache、Cognito、CloudFront、ecspressoとlambrollなどを1つのファイルずつで説明しています。

ADRは決定を変えても書き換えず、新しいADRで置き換えます。Terraformの動かし方はGitHub Actions（0002）からHCP Terraform（0003）に移り、HashiCorpのCIの侵害とHCP Terraformの停止（2026-12）を受けて、今の手元からのapply（0010）になりました。この経緯は3つのADRに残っています。

## CI/CDとセキュリティ

- CI（GitHub Actions）は、変更のあった側だけlint、型検査、テスト、E2Eテスト、コンテナイメージのビルドを並列に動かします。Trivyで依存の脆弱性、秘密の値、DockerfileとTerraformの設定ミスを検査し、結果をActionsのArtifactに残します。
- ワークフローのアクションはpinactでコミットのSHAに固定しています。
- アプリはdevelopへのpushでstgに自動でデプロイし、mainへのpushでprdに承認付きでデプロイします。prdには、stgで確かめたイメージを同じダイジェストのまま写して使い、mainからは作り直しません。ECSはecspresso、Lambdaはlambrollでデプロイします。
- GitHub ActionsからAWSへはOIDCで一時的な権限を受け取り、アクセスキーを保存しません。
- AWSのアカウントはAWS Organizationsで環境ごとに分けています。prdのRDSはAWS Backupで毎日バックアップを取り、35日残します。

仕組みの詳細は[docs/design/cicd/app-deploy.md](docs/design/cicd/app-deploy.md)と[docs/design/cicd/terraform.md](docs/design/cicd/terraform.md)にあります。

## 費用を抑える工夫

stgとprdは日本時間の12:00〜翌3:00だけ動かしています。時間外はEventBridge SchedulerがECSのタスク数を0にし、RDSとNATインスタンスを止めます。止めている間はCloudFrontがメンテナンスのページを返します。手元からは`make aws-up ENV=stg`と`make aws-down ENV=stg`で起動と停止ができます。

ほかに、NATゲートウェイの代わりにNATインスタンスを使っています。ElastiCacheは止める機能がないServerlessなので、時間外も動かしたままにしています。消して作り直しても安くなるのは月に約5.6 USDだけだからです（[ADR-0007](docs/adr/0007-websocket-elasticache-serverless.md)）。マルチAZやバックアップのように可用性のための構成は、料金を理由に省いていません。

## 進み具合と今後の課題

作業は[作業計画](docs/roadmap.md)のStep 0〜9に分けて進めています。Step 6（添付ファイル）まで終え、今はStep 7（監視と通知）に取り組んでいます。

| Step | 内容 | 状態 |
|---|---|---|
| 0〜2 | リポジトリの準備、アプリの最小限、CI | 済み |
| 3〜4 | stgとprdの環境、CD、マルチAZ、WAF、バックアップ | 済み（一部は保留） |
| 5 | WebSocketによるリアルタイム化 | 済み |
| 6 | 添付ファイルの処理 | 済み |
| 7 | CloudWatchのアラームとダッシュボード、Slackへの通知 | 作業中 |
| 8 | SLOの目標値と、AWS FISでわざと起こした障害の記録 | これから |
| 9 | 月額の費用のまとめと仕上げ | これから |

まだできていないことは次のとおりです。

- 組織のCloudTrail、GuardDuty、Security Hub。検知の結果とログを集めるsecurityとlog-archiveのアカウントを、組織のアカウントの数の上限のために作れていません。
- バックアップからの復元の試験。手順は[docs/operations/rds-restore.md](docs/operations/rds-restore.md)に書いてあり、試した結果はまだ書いていません。
- WAFのSQLインジェクションのルールは、誤検知を確かめるまで止めずに数えるだけにしています。

## リポジトリの中身

| フォルダ | 中身 |
|---|---|
| `infra/` | Terraform。共通のモジュール（`infra/modules/aws/`）と環境ごとのルート（`infra/stg/`、`infra/prd/`） |
| `backend/` | Django、Django Channels、Django REST framework。ECSのタスク定義（`backend/ecspresso/`）と、添付ファイルとプロフィール画像を処理するLambda（`backend/ops/`）もここにある |
| `frontend/` | React、Vite、React Aria Components、Tailwind CSS |
| `.github/` | CI、stgとprdへのデプロイのワークフロー、Dependabot、issueとPRのテンプレート |
| `docs/` | 構成の全体像、ADR、作業計画、運用の手順（Runbook）、構成図の元のファイル |
| `.claude/` | Claude Codeの設定とskill |

ファイルごとの説明は[INDEX.md](INDEX.md)、文書の目次と用語表は[docs/README.md](docs/README.md)にあります。

## 開発の進め方

開発はGitHubのissueを単位にし、実装とレビューへの対応をClaude Codeに任せています。PRのレビューはCodexが行い、マージは人が行います。仕組みは[docs/development/loop-engineering.md](docs/development/loop-engineering.md)にあります。

## 手元で動かす

[mise](https://mise.jdx.dev/)とDockerが要ります。詳しい手順は[docs/development/local-setup.md](docs/development/local-setup.md)にあります。

```bash
mise install
make setup
make db-up
make -C backend migrate
make -C backend run-asgi
```

別のターミナルで画面の開発サーバーを動かします。

```bash
make -C frontend dev
```

検査とテストはCIと同じコマンドで動かせます。`make help`で入口の一覧が出ます。

```bash
make lint
make test
```

| 種類 | 使うもの |
|---|---|
| バックエンド | Python、Django、Django Channels、Django REST framework、uv |
| フロントエンド | TypeScript、React、Vite、React Aria Components、Tailwind CSS、pnpm |
| インフラ | Terraform、AWS、ecspresso、lambroll |
| CI/CD | GitHub Actions、Trivy、pinact |

## ライセンス

- コードと文書は[MIT](LICENSE)です。
- ほかのリポジトリから取り込んだファイルは、それぞれ元のライセンスのままです。場所とライセンスは[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)にあります。
