# realtime-chat-aws

作成日：2026-11-25
更新日：2026-12-14

ルーム（チャットの部屋）の中で、メッセージや画像、動画、PDFを送り合えるチャットサービスをAWS上に作るリポジトリです。主題はインフラ、CI/CD、セキュリティ、運用です。フロントエンドとバックエンドはインフラの上で動かすための最小限にしています。

- 初めて読む方は[docs/overview.md](docs/overview.md)から読んでください。何を作り、何を作らないかをまとめています。
- AWS構成の全体像は[docs/design/architecture.md](docs/design/architecture.md)、構成を選んだ理由は[docs/adr/](docs/adr/README.md)にあります。
- 文書の一覧と用語表は[docs/README.md](docs/README.md)、リポジトリのフォルダ構成は[INDEX.md](INDEX.md)にあります。

## リポジトリにあるもの

- バックエンド（Django、Django Channels）とフロントエンド（React、Vite）。ルーム、メンバーの招待、WebSocketでのメッセージの送受信、画像、動画、PDFの添付、Cognitoのログイン
- 添付ファイルとプロフィール画像を処理するLambda（`backend/ops/step-functions/`、`backend/ops/avatar/`）
- stgとprdのTerraform（`infra/`）
- 検査とテストの入口（Makefile）
- GitHub ActionsのCIと、stgとprdへのデプロイ。Dependabot、issueとPRのテンプレート
- Claude Codeの設定とskill
- 構成の全体像、作業計画、ADR、運用の手順

## 構成

```
ブラウザ → CloudFront ＋ WAF → ALB → ECS on Fargate（Django、2つの AZ）
                                          ├─ RDS for PostgreSQL（メッセージの保存）
                                          ├─ ElastiCache（タスクの間のメッセージの配信）
                                          └─ S3（添付ファイル）→ Step Functions ＋ Lambda（サムネイル）
```

詳しくは[docs/design/architecture.md](docs/design/architecture.md)にあります。

## 開発の始め方

1. [docs/development/local-setup.md](docs/development/local-setup.md)の手順で開発者のPCで動かします。
2. `make help`で検査とテストの入口の一覧を見られます。

ブランチとPRの決まりは[docs/development/contributing.md](docs/development/contributing.md)にあります。

| 種類 | 使うもの |
|---|---|
| バックエンド | Python、Django、Django REST framework、uv |
| フロントエンド | TypeScript、React、Vite、React Aria Components、Tailwind CSS、pnpm |
| インフラ | Terraform、AWS |
| CI/CD | GitHub Actions |

## ライセンス

- コードと文書は[MIT](LICENSE)です。
- ほかのリポジトリから取り込んだファイルは、それぞれ元のライセンスのままです。場所とライセンスは[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)にあります。
