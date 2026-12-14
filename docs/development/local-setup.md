# 開発者の PC での動かし方

コマンドは Makefile の入口から動かします。リポジトリ直下の `make help` で全体の入口、`backend/` と `frontend/` の `make help` でそれぞれの入口を見られます。

1. 開発に使うコマンドを [mise](https://mise.jdx.dev/) で入れます。
   1. 入れたコマンドを PATH から使えるように、シェルの設定ファイルで mise を有効にします。bash なら `~/.bashrc` に `eval "$(mise activate bash)"`、zsh なら `~/.zshrc` に `eval "$(mise activate zsh)"` を書き、シェルを開き直します。エディタや CI のように対話のシェルを使わないところでは、`~/.local/share/mise/shims` を PATH に足します（[Shims](https://mise.jdx.dev/dev-tools/shims.html)）。
   2. リポジトリ直下で `mise install` を実行すると、`mise.toml` に書いた版の Node.js、Python、uv、Terraform、tflint、SOPS、age、Trivy が入ります。
   3. pnpm は Corepack で入れます。Node.js 25 からは Corepack が同梱されないので、`npm install -g corepack` で Corepack を入れてから `corepack enable` を実行します。pnpm の版は `frontend/package.json` の `packageManager` で決まります。
2. リポジトリ直下で `make setup` を実行し、バックエンドとフロントエンドの依存を入れます。
3. `make db-up` で PostgreSQL と Valkey を起動します。5432番がほかで使われているときは、`POSTGRES_PORT=5433 make db-up` のようにポートを変え、`DATABASE_URL=postgres://postgres:postgres@localhost:5433/postgres` を環境変数で渡します。Valkey の 6379番がほかで使われているときは、`VALKEY_PORT=6380 make db-up` のようにポートを変え、`CHANNEL_LAYER_URL=redis://127.0.0.1:6380/0` を環境変数で渡します。
4. `backend/` で `make migrate`、`make run` を実行します。
   - `make run` は Django の開発サーバー（WSGI）で、WebSocket（`/ws/rooms/<room_id>/`）を受けません。WebSocket も試すときは、代わりに `make run-asgi` を使います。uvicorn で ASGI のアプリ（`config.asgi`）を動かし、HTTP の API と WebSocket を同じ 8000番で受けます。管理画面の CSS などの静的ファイルは配信しません。
   - メッセージを送ると、Valkey を通して同じルームの WebSocket に配ります。Valkey が動いていないと配信は失敗しますが、メッセージは保存され、送信の API は 201 を返します。
   - 独自の利用者のモデル（`accounts.User`）に切り替える前に `migrate` した DB は、`InconsistentMigrationHistory` で止まります。標準の利用者のモデルを前提にしたマイグレーション（`admin`、`auth` など）が、すでに適用されているためです。ローカルの DB には残すべきデータがないので、DB を作り直します。
     1. リポジトリ直下で `docker compose down -v` を実行します。PostgreSQL のボリュームを消します。
     2. `make db-up` で PostgreSQL を起動し直します。
     3. `make -C backend migrate` でマイグレーションを適用します。
   - `POSTGRES_PORT` を変えている場合は、`make db-up` にも同じ `POSTGRES_PORT` を付け、`DATABASE_URL` を同じポートに合わせます（手順3）。
5. `frontend/` で `make dev` を実行します。
   - Vite の開発サーバーは、`/api` へのリクエストと `/ws` の WebSocket を `http://localhost:8000` に転送します（`server.proxy`）。stg と prd と同じく、フロントエンドと API を同じオリジンから配信する形にして、セッション Cookie と CSRF トークンをそのまま使うためです。
   - チャットの画面は、新しいメッセージを WebSocket で受けます。`make run`（WSGI）では WebSocket がつながりません。画面はつなぎ直すたびに一覧を取り直すので、ほかの人のメッセージは、つなぎ直しの間隔（1秒から30秒）だけ遅れて出ます。チャットを試すときは `make run-asgi` を使います。
   - 転送のときに `Host` のヘッダーを書き換えません（`changeOrigin: false`）。Django の CSRF の検査は、POST の `Origin` と `Host` が同じオリジンかを見るので、書き換えると 403 になります。
6. 手元では、Cognito を使わずに仮のログインを使います。仮のログインと管理画面は、AWS の環境の設定（`config.settings.deployed`）にはありません。
   - `make -C backend createsuperuser` か管理画面（`/admin/`）で利用者を作ります。
   - 画面のログインのボタンは `/api/login/` に飛び、バックエンドが仮のログイン（`/api/auth/login/`）に飛ばします。ログインすると、元の画面に戻ります。
   - ログアウトのボタンを押すと、セッションが終わって画面のトップに戻ります。
   - stg と prd のログイン（Cognito）の流れは、[構成の全体像](../design/architecture.md)の 3.7章にあります。
7. 検査とテストは、リポジトリ直下の `make lint` と `make test` で動かします。CI と同じコマンドです。
8. E2E テスト（Playwright）は、リポジトリ直下の `make e2e` で動かします。2人の利用者が別々のブラウザのコンテキストでログインし、同じルームでメッセージを送り合うことを確かめます。
   1. 初回は `frontend/` で `pnpm exec playwright install chromium` を実行してブラウザを入れます。
   2. `make db-up` で PostgreSQL と Valkey を起動しておきます。WebSocket の配信に Valkey を使います。既定の接続先は開発の Django と同じ `redis://127.0.0.1:6379/0` で、ほかの接続先は `E2E_CHANNEL_LAYER_URL` で渡します。配信は Valkey の Pub/Sub で、DB の番号では分かれないので、channel layer の prefix を `e2e` にして開発の Django と配信が混ざらないようにしています。
   3. `make e2e` を実行します。Playwright（`frontend/playwright.config.ts` の `webServer`）が次の2つを起動し、テストが終わると止めます。
      - Django（`http://127.0.0.1:8001`、設定は `config.settings.e2e`）。WebSocket を受けるため、`runserver` ではなく ASGI のサーバー（uvicorn）で動かします。起動の前に `manage.py prepare_e2e` が、E2E の DB がなければ作り、マイグレーションを適用し、テストの利用者 `e2e-alice`、`e2e-bob`、`e2e-carol` を作ります。
      - 画面をビルドして配信する `vite preview`（`http://localhost:4173`）。`/api` へのリクエストと `/ws` の WebSocket は 8001番の Django に転送します。画面と API が同じオリジンになるので、セッション Cookie と CSRF トークンがそのまま使えます。
   - E2E の DB は、開発に使う DB と分けます。既定は `postgres://postgres:postgres@localhost:5432/e2e` で、ほかの接続先は `E2E_DATABASE_URL` で渡します（例：`E2E_DATABASE_URL=postgres://postgres:postgres@localhost:5433/e2e make e2e`）。`DATABASE_URL` は E2E では使いません。
   - テストの利用者のパスワードは、公開してよいテスト用の固定の値で、`frontend/e2e/users.ts` にあります。E2E の DB のほかでは使いません。
   - `make e2e` は何度動かしても構いません。DB と利用者がすでにあれば、そのまま使います。テストが作るルームは、名前に時刻を付けて毎回別のものにします。
   - Playwright は、8001番と 4173番で動いているサーバーを使い回しません。手元でも CI でも、どちらかのポートが使われていると `make e2e` は失敗します。`make run`（8000番）は止めなくて構いませんが、`vite preview` などで 4173番を使っているときは、止めてから動かします。
   - 結果のレポートは `frontend/playwright-report/` に出ます。`frontend/` で `pnpm exec playwright show-report` を実行すると、ブラウザで見られます。
9. API を変えたら、リポジトリ直下で `make api` を実行します。`api/openapi.yaml` を出力し、フロントエンドの型（`frontend/src/api/schema.d.ts`）を作り直します。リクエストの本文は `RoomRequest`、レスポンスは `Room` のように別の型になります。

## Makefile の分け方

| ファイル | 中身 |
|---|---|
| `Makefile` | リポジトリ全体の入口。`make lint` などは、各サービスの Makefile の同じ名前の入口を呼ぶ |
| `mk/common.mk` | すべての Makefile が読み込む。`help`、`ENV` の検査（`stg` か `prd`）、コミットのハッシュ |
| `mk/python.mk`、`mk/pnpm.mk` | 言語ごとの `setup`、`lint`、`fix`、`test` |
| `mk/aws.mk` | ECR へのイメージの登録（`release-image ENV=stg`）と、Parameter Store のイメージのタグ。AWS のアカウント ID は書かず、ログイン中のプロファイルから引く |
| `mk/lambda.mk` | Lambda のコンテナイメージを手元で起動して呼ぶ入口（`run-local`、`invoke-local`） |
| `backend/Makefile`、`frontend/Makefile` | 上の `.mk` を include し、サービスに固有の入口（`migrate`、`schema`、`gen-api`、`e2e` など）を足す |
| `backend/ops/step-functions/*/Makefile` | 添付の処理の Lambda ごとの入口。`mk/python.mk`、`mk/aws.mk`、`mk/lambda.mk` を include する。リポジトリ直下の `*-step-functions` の入口が、すべてのフォルダを順に呼ぶ |

サービスを足すときは、次の3つを行います。

1. そのディレクトリに Makefile を置き、先頭で `ROOT_DIR := ../` と `include $(ROOT_DIR)mk/python.mk` のように読み込みます。入口の名前は `setup`、`lint`、`fix`、`test` にそろえます。
2. リポジトリ直下の `Makefile` の `SERVICES` にサービス名を足します。
3. 同じ `Makefile` に `setup-<サービス名>`、`fix-<サービス名>`、`lint-<サービス名>`、`test-<サービス名>` の入口を足し、それぞれ `$(MAKE) -C <サービス名> <入口>` を呼びます。backend と frontend の入口と同じ形です。

2と3を忘れると、リポジトリ直下の `make test` はそのサービスを飛ばしたまま成功します。
