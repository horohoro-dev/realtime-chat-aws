# リポジトリのフォルダ構成

作成日：2026-11-25
更新日：2026-12-14

このリポジトリのフォルダ構成です。文書の目次は[docs/README.md](docs/README.md)にあります。

（予定）はこれから作るものです。

```
realtime-chat-aws/
├── README.md                     # 概要と、文書・構成・開発の始め方への入口
├── INDEX.md                      # このファイル
├── LICENSE                       # MIT
├── THIRD_PARTY_NOTICES.md        # 取り込んだファイルのライセンス
├── CLAUDE.md                     # Claude Code と人が守る決まり（言語、公開してよい内容、PR、コメント、検査、ライセンス）
├── AGENTS.md                     # Codex などのエージェント向けの決まりと、Codex のレビューの基準
├── Makefile                      # リポジトリ全体の入口。make help で一覧。中身は各サービスの Makefile に任せる
├── mk/                           # 各サービスの Makefile が include する共通の入口
│   ├── common.mk                 # help、ENV の検査、コミットのハッシュ
│   ├── python.mk                 # uv のサービスの setup、lint、fix、test
│   ├── pnpm.mk                   # pnpm のパッケージの setup、lint、fix、test、build、dev
│   ├── aws.mk                    # ECR へのイメージの登録と、Parameter Store のイメージのタグ
│   └── lambda.mk                 # Lambda のコンテナイメージを手元で起動して呼ぶ（run-local、invoke-local）
├── mise.toml                     # 開発に使うコマンドの版（uv、Terraform、tflint、SOPS、age、Trivy など）
├── docker-compose.yml            # 開発者の PC で使う PostgreSQL
├── .editorconfig                 # 文字コード、改行、インデント
├── .gitignore                    # 秘密情報、tfstate、ビルドの生成物
│
├── .claude/
│   ├── settings.json             # 許可と拒否のコマンド、フック
│   ├── hooks/
│   │   ├── session-start.sh      # クラウドセッションで uv と pnpm の依存、Terraform と tflint を入れる
│   │   ├── check-history-comments.py  # 経緯を書いたコメントを指摘する
│   │   ├── lint-edited-file.py   # 編集したファイルを整形し（Biome、ruff、terraform fmt）、残った lint の違反を返す
│   │   └── check-before-stop.py  # 応答を終える前に lint と型検査を動かし、失敗なら直させる
│   ├── rules/
│   │   └── frontend.md           # フロントエンドの UI の決まり。frontend/ を読み書きするときに読み込む
│   ├── scripts/
│   │   ├── wait-pr-checks.sh     # PR の check run がすべて終わるまで待つ
│   │   └── wait-codex-review.sh  # PR の commit への Codex のレビューが終わるまで待つ
│   └── skills/                   # issue-loop、tasks-to-issues と、取り込んだ skill
│
├── docs/
│   ├── README.md                 # 文書の目次と用語表
│   ├── overview.md               # 概要。初めて読む人向け
│   ├── roadmap.md                # Step ごとの作業計画
│   ├── adr/                      # ADR。README.md に一覧と書き方
│   ├── ideas/                    # 作業計画にまだ入れていない機能の案。機能ごとのフォルダ。README.md に一覧
│   ├── design/
│   │   ├── architecture.md       # AWS 構成の全体像と、論点ごとの方針
│   │   ├── step1-app.md          # Step 1 のアプリのモデル、API、画面、仮のログイン
│   │   ├── step6-attachments.md  # Step 6 の添付ファイルのアップロード、検査、サムネイル、失敗の通知
│   │   ├── user-id.md            # 利用者の ID と表示名、招待を ID で行うこと
│   │   └── cicd/
│   │       ├── terraform.md      # Terraform の plan と apply の仕組み
│   │       └── app-deploy.md     # バックエンド、フロントエンド、Lambda のデプロイの仕組み
│   ├── development/
│   │   ├── contributing.md       # ブランチの運用、PR とレビュー、人に見せる前の検査
│   │   ├── frontend-rules.md     # React などの書き方の決まりと、Biome のルールの意図
│   │   ├── backend-rules.md      # Python の書き方の決まりと、ruff のルールの意図
│   │   ├── local-setup.md        # 開発者の PC での動かし方
│   │   └── loop-engineering.md   # issue から PR までを Claude Code に進めさせる仕組み
│   └── operations/               # 運用の手順（NAT インスタンスの AMI、RDS の復元、Slack の通知、Terraform）。監視、ポストモーテムは（予定）
│
├── api/
│   └── openapi.yaml              # API 定義。バックエンドが出力し、フロントエンドが型を生成する（make api）
│
├── backend/                      # Django。uv で依存を管理する
│   ├── Makefile                  # mk/python.mk と mk/aws.mk を include。run、migrate、schema など
│   ├── pyproject.toml、uv.lock   # 依存と、Ruff と pytest の設定
│   ├── manage.py
│   ├── Dockerfile                # AWS で動かすイメージ。gunicorn で起動する。CI の backend-image でビルドと検査をする
│   ├── config/settings/          # base.py、local.py、test.py、e2e.py、deployed.py（AWS の環境）
│   ├── apps/                     # 機能ごとの Django のアプリ（accounts、rooms、database、e2e）
│   ├── ecspresso/                # ECS のタスク定義とサービス。<タスク>/<env>/ の下に置く（docs/design/cicd/app-deploy.md）
│   ├── ops/step-functions/       # 添付ファイルを処理する Lambda。フォルダごとに依存、Makefile、Dockerfile を持つ
│   ├── ops/avatar/               # プロフィール画像を作る Lambda。フォルダごとに依存、Makefile、Dockerfile を持つ
│   └── tests/
│
├── frontend/                     # React、TypeScript、Vite。pnpm で依存を管理する
│   ├── Makefile                  # mk/pnpm.mk を include。gen-api、e2e など
│   ├── PRODUCT.md、DESIGN.md     # 画面の利用者と目的、見た目の決まり（impeccable の skill が読む）
│   ├── maintenance.html          # 環境を止めている時間帯に CloudFront が返すページ
│   ├── package.json              # packageManager で pnpm の版を決める
│   ├── pnpm-lock.yaml
│   ├── .nvmrc                    # Node.js の版
│   ├── biome.json                # 整形とリントの設定（docs/development/frontend-rules.md）
│   ├── biome-plugins/            # Biome の独自ルール（GritQL）
│   ├── vite.config.ts            # Vite と Vitest の設定
│   ├── playwright.config.ts      # E2E テストの設定。Django の開発サーバーと、ビルドした画面の vite preview を起動して動かす
│   ├── e2e/                      # Playwright の E2E テスト
│   └── src/
│       └── api/schema.d.ts       # api/openapi.yaml から生成した API の型。Biome の検査の対象外
│
├── infra/                        # Terraform。環境ごとのルート（stg、prd）と、共通のモジュール（modules/aws/）
│
├── scripts/
│   ├── aws_cost_cutter/          # stg と prd の API のタスク、RDS、NAT インスタンスを手元から止めて動かす（make aws-up、aws-down）
│   └── terraform_import/         # 空の state の plan から、既存のリソースの import ブロックを作る
│
└── .github/
    ├── ISSUE_TEMPLATE/task.yml   # issue ループの単位になる issue の項目
    ├── pull_request_template.md  # PR の項目。1行目が Fixes #
    ├── CODEOWNERS                # .github/、.claude/、infra/、deploy/ は管理者のレビューを必須にする
    ├── dependabot.yml            # 依存ライブラリの更新
    ├── actions/                  # デプロイのワークフローが使う composite action（docs/design/cicd/app-deploy.md）
    ├── scripts/                  # Trivy の結果の表、Parameter Store の読み取り、古い画面のファイルの削除
    └── workflows/
        ├── ci.yml                # PR の検査。changes で変更を判定し、必要なジョブだけ並列に動かす。テストと Trivy の結果を Artifact に残す
        ├── pinact.yaml           # アクションがコミットハッシュで固定されているかの検査
        ├── deploy-stg.yml        # develop への push で、stg のバックエンドとフロントエンドをデプロイする
        ├── deploy-prd.yml        # main への push で、stg で確かめたイメージと画面を prd にデプロイする（承認付き）
        ├── deploy-step-functions-stg.yml  # develop への push で、添付の処理の Lambda を stg にデプロイする
        ├── deploy-step-functions-prd.yml  # main への push で、stg の Lambda のイメージを prd に写してデプロイする（承認付き）
        ├── deploy-avatar-stg.yml          # develop への push で、プロフィール画像の Lambda を stg にデプロイする
        └── deploy-avatar-prd.yml          # main への push で、stg の Lambda のイメージを prd に写してデプロイする（承認付き）
```

`planning/`はまだ決めていない論点と、決めたことの記録です。固まった内容は`docs/`に移します。

## 置き場所の決まり

- 設計を変えるときは、`docs/design/`の該当するファイルを直します。決定の理由が変わるときは、`docs/adr/`に新しいADRを足します。
- 運用の手順は`docs/operations/`、開発の進め方は`docs/development/`に置きます。
- コードを入れたら、このINDEX.mdの（予定）の印を外します。
