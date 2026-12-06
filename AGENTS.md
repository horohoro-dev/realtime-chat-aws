# AGENTS.md

このリポジトリで作業するエージェント向けの決まりです。言語、公開してよい内容、コメントの書き方、検査の決まりは [CLAUDE.md](CLAUDE.md) にあり、ここでも同じものに従います。

## Code Review Rules

レビューは日本語で書いてください。指摘は、マージの前に直すべき問題だけにしてください。

### 全体

- 公開リポジトリです。AWS のアカウント ID、アクセスキー、メールアドレス、秘密の値（DJANGO_SECRET_KEY、OIDC_CLIENT_SECRET、DB のパスワード）が、コード、設定、文書、ログの出力に含まれていないかを確認してください。
- `biome-ignore` と `noqa` で検査を抑止しているところに、正当な理由が書かれているかを確認してください。

### バックエンド（`backend/`）

- ルームのメンバーかどうかの確認が、API と WebSocket のそれぞれで漏れていないかを確認してください。
- メンバーでないルームのメッセージや添付ファイルを、ID を指定するだけで読めないかを確認してください。
- 書き方の決まりは [docs/development/backend-rules.md](docs/development/backend-rules.md) にあります。

### フロントエンド（`frontend/`）

- トースト通知を使わず、インラインの Alert かページ遷移を使っているか。パッケージマネージャーは pnpm で、npm と yarn は使いません。
- Effect を外部のシステムとの同期にだけ使っているか。サーバーのデータを `src/api/queries/` の TanStack Query のフック以外で取得したり、state にコピーしたりしていないか。
- クエリキーに、取得に効く値（絞り込みの条件、ID）がすべて入っているか。useMemo、useCallback、memo を書いていないか（React Compiler が入れます）。props の配列やオブジェクトの中身を書き換えていないか。
- 書き方の決まりは [docs/development/frontend-rules.md](docs/development/frontend-rules.md) にあります。

### インフラ（`infra/`）

- アカウント ID などの公開しなくてよい値を、SSM パラメータストアの `/chat/terraform/` から読んでいるか。
- IAM の権限が広すぎないか。暗号化と公開範囲の設定が抜けていないか。

### ワークフロー（`.github/`）

- 既定の権限が `contents: read` で、`id-token: write` と `pull-requests: write` は要るジョブにだけ付いているか。
- `pull_request_target` を使っていないか。アクションの版をコミットハッシュで固定しているか。`set -x` を使っていないか。
- Terraform の plan と apply をワークフローで動かしていないか（HCP Terraform で動かします）。

### 指摘しないもの

- AWS の資源の変更は、ワークフローと HCP Terraform の apply だけで行う前提です。この前提の外の変更（コンソールでの手作業など）への備えは指摘しないでください。
- `.github/` では、runner の途中停止での値のずれと、まれな場合分けは指摘しないでください。
- `docs/` では、同時操作での細かな競合、まれな場合分け、実装の段階で決めればよい細部は指摘しないでください。
- 分岐や備えを足すより、単純なコードを優先します。ただし、ルームのメンバーかどうかの確認と、秘密の値の扱いは、まれな場合や同時操作での競合でも指摘してください。
