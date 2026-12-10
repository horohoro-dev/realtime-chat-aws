# AGENTS.md

このリポジトリで作業するエージェント向けの決まりです。言語、公開してよい内容、コメントの書き方、検査の決まりは [CLAUDE.md](CLAUDE.md) にあり、ここでも同じものに従います。

## Code Review Rules

レビューは日本語で書いてください。指摘は、マージの前に直すべき問題だけにしてください。

個人のポートフォリオで、利用者は少ないです。まれな場合に備える分岐を足すより、読んで説明できる単純さを優先します。

### 全体

- 公開リポジトリです。AWS のアカウント ID、アクセスキー、メールアドレス、秘密の値（DJANGO_SECRET_KEY、OIDC_CLIENT_SECRET、DB のパスワード）が、コード、設定、文書、ログの出力に含まれていないかを確認してください。
- `biome-ignore` と `noqa` で検査を抑止しているところに、正当な理由が書かれているかを確認してください。

### バックエンド（`backend/`）

- ルームのメンバーかどうかの確認が、API と WebSocket のそれぞれで漏れていないかを確認してください。
- メンバーでないルームのメッセージや添付ファイルを、ID を指定するだけで読めないかを確認してください。
- 書き方の決まりは [docs/development/backend-rules.md](docs/development/backend-rules.md) にあります。

### フロントエンド（`frontend/`）

- トースト通知を使わず、インラインの Alert かページ遷移を使っているか。パッケージマネージャーは pnpm で、npm と yarn は使いません。
- props や state から計算できる値を useEffect で state に入れていないか。利用者の操作で決まる処理を、イベントハンドラではなく useEffect に書いていないか。
- サーバーのデータを `src/api/queries/` の TanStack Query のフック以外で取得したり、state にコピーしたりしていないか。クエリキーに、取得に効く値（絞り込みの条件、ID）がすべて入っているか。
- useMemo、useCallback、memo を書いていないか（React Compiler が入れます）。props の配列やオブジェクトの中身を書き換えていないか。
- 書き方の決まりは [docs/development/frontend-rules.md](docs/development/frontend-rules.md) にあります。

### インフラ（`infra/`）

- アカウント ID などの公開しなくてよい値を、SSM パラメータストアの `/chat/terraform/` から読んでいるか。
- IAM の権限が広すぎないか。暗号化と公開範囲の設定が抜けていないか。

### ワークフロー（`.github/`）

- 既定の権限が `contents: read` で、`id-token: write` と `pull-requests: write` は要るジョブにだけ付いているか。
- `pull_request_target` を使っていないか。アクションの版をコミットハッシュで固定しているか。`set -x` を使っていないか。
- Terraform の plan と apply をワークフローで動かしていないか（HCP Terraform で動かします。HCP Terraform が使えない間は手元から動かします。ADR-0010）。

### 文書（`docs/`）

- [docs/README.md](docs/README.md) の用語表と同じ語を使っているか。文書どうしで内容が食い違っていないか。

### 指摘しないもの

- WebSocket の配信に使う Valkey（ElastiCache）とその接続が、一時的に落ちる、切れる、応答しなくなる場合の振る舞いは受け入れています（[ADR 0007](docs/adr/0007-websocket-elasticache-serverless.md)）。その間の配信と「接続を閉じる」知らせが届かないこと、ログアウトやメンバーの削除の後も WebSocket の接続が最大1時間（接続の寿命）残ることは指摘しないでください。これを防ぐための再送、再試行、配信のたびの確認、channel layer の内部の書き換えも求めないでください。Valkey が正常に動いているときの失敗と、接続するときの認可の漏れは指摘してください。
- `.github/` の運用の前提：ECS のサービスとタスク定義を変えるのはデプロイのワークフローだけで、インフラの変更は Terraform の apply だけで行います（HCP Terraform。HCP Terraform が使えない間は手元からの apply。ADR-0010）。コンソールからは変えません。デプロイは concurrency で1つずつ動きます。この前提の外で起きること（人の手での変更、ワークフローと人の作業の重なり）、runner が途中で止まったときの値のずれ、まれな場合分けは指摘しないでください。前提の中で実際に起きる失敗と、セキュリティの問題は指摘してください。
- `docs/` では、同時操作での細かな競合、まれな場合分け、実装の段階で決めればよい細部は指摘しないでください。
- `.claude/skills/impeccable/` は取り込んだ skill で、上流のファイルを書き換えずに置いています（THIRD_PARTY_NOTICES.md）。この中と、lock ファイル（`pnpm-lock.yaml`、`uv.lock`、`.terraform.lock.hcl`）は指摘しないでください。
