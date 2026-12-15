# 開発者のPCでの動かし方

コマンドはMakefileの入口から動かします。リポジトリ直下の`make help`で全体の入口、`backend/`と`frontend/`の`make help`でそれぞれの入口を見られます。

1. 開発に使うコマンドを[mise](https://mise.jdx.dev/)で入れます。
   1. 入れたコマンドをPATHから使えるように、シェルの設定ファイルでmiseを有効にします。bashなら`~/.bashrc`に`eval "$(mise activate bash)"`、zshなら`~/.zshrc`に`eval "$(mise activate zsh)"`を書き、シェルを開き直します。エディタやCIのように対話のシェルを使わないところでは、`~/.local/share/mise/shims`をPATHに足します（[Shims](https://mise.jdx.dev/dev-tools/shims.html)）。
   2. リポジトリ直下で`mise install`を実行すると、`mise.toml`に書いた版のNode.js、Python、uv、Terraform、tflint、SOPS、age、Trivyが入ります。
   3. pnpmはCorepackで入れます。Node.js 25からはCorepackが同梱されないので、`npm install -g corepack`でCorepackを入れてから`corepack enable`を実行します。pnpmの版は`frontend/package.json`の`packageManager`で決まります。
2. リポジトリ直下で`make setup`を実行し、バックエンドとフロントエンドの依存を入れます。
3. `make db-up`でPostgreSQLとValkeyを起動します。5432番がほかで使われているときは、`POSTGRES_PORT=5433 make db-up`のようにポートを変え、`DATABASE_URL=postgres://postgres:postgres@localhost:5433/postgres`を環境変数で渡します。Valkeyの6379番がほかで使われているときは、`VALKEY_PORT=6380 make db-up`のようにポートを変え、`CHANNEL_LAYER_URL=redis://127.0.0.1:6380/0`を環境変数で渡します。
4. `backend/`で`make migrate`、`make run`を実行します。
   - `make run`はDjangoの開発サーバー（WSGI）で、WebSocket（`/ws/rooms/<room_id>/`）を受けません。WebSocketも試すときは、代わりに`make run-asgi`を使います。uvicornでASGIのアプリ（`config.asgi`）を動かし、HTTPのAPIとWebSocketを同じ8000番で受けます。管理画面のCSSなどの静的ファイルは配信しません。
   - メッセージを送ると、Valkeyを通して同じルームのWebSocketに配ります。Valkeyが動いていないと配信は失敗しますが、メッセージは保存され、送信のAPIは201を返します。
   - 独自の利用者のモデル（`accounts.User`）に切り替える前に`migrate`したDBは、`InconsistentMigrationHistory`で止まります。標準の利用者のモデルを前提にしたマイグレーション（`admin`、`auth`など）がすでに適用されているためです。ローカルのDBには残すべきデータがないので、DBを作り直します。
     1. リポジトリ直下で`docker compose down -v`を実行します。PostgreSQLのボリュームを消します。
     2. `make db-up`でPostgreSQLを起動し直します。
     3. `make -C backend migrate`でマイグレーションを適用します。
   - `POSTGRES_PORT`を変えている場合は、`make db-up`にも同じ`POSTGRES_PORT`を付け、`DATABASE_URL`を同じポートに合わせます（手順3）。
5. `frontend/`で`make dev`を実行します。
   - Viteの開発サーバーは`/api`へのリクエストと`/ws`のWebSocketを`http://localhost:8000`に転送します（`server.proxy`）。stgとprdと同じく、フロントエンドとAPIを同じオリジンから配信する形にして、セッションCookieとCSRFトークンをそのまま使うためです。
   - チャットの画面は新しいメッセージをWebSocketで受けます。`make run`（WSGI）ではWebSocketがつながりません。画面はつなぎ直すたびに一覧を取り直すので、ほかの人のメッセージはつなぎ直しの間隔（1秒から30秒）だけ遅れて出ます。チャットを試すときは`make run-asgi`を使います。
   - 転送のときに`Host`のヘッダーを書き換えません（`changeOrigin: false`）。DjangoのCSRFの検査は、POSTの`Origin`と`Host`が同じオリジンかを見るので、書き換えると403になります。
6. 手元ではCognitoを使わずに仮のログインを使います。仮のログインと管理画面はAWSの環境の設定（`config.settings.deployed`）にはありません。
   - `make -C backend createsuperuser`か管理画面（`/admin/`）で利用者を作ります。
   - 画面のログインのボタンは`/api/login/`に飛び、バックエンドが仮のログイン（`/api/auth/login/`）に飛ばします。ログインすると、元の画面に戻ります。
   - ログアウトのボタンを押すと、セッションが終わって画面のトップに戻ります。
   - stgとprdのログイン（Cognito）の流れは、[構成の全体像](../design/architecture.md)の3.7章にあります。
7. 検査とテストはリポジトリ直下の`make lint`と`make test`で動かします。CIと同じコマンドです。
8. E2Eテスト（Playwright）はリポジトリ直下の`make e2e`で動かします。2人の利用者が別々のブラウザのコンテキストでログインし、同じルームでメッセージを送り合うことを確かめます。
   1. 初回は`frontend/`で`pnpm exec playwright install chromium`を実行してブラウザを入れます。
   2. `make db-up`でPostgreSQLとValkeyを起動しておきます。WebSocketの配信にValkeyを使います。既定の接続先は開発のDjangoと同じ`redis://127.0.0.1:6379/0`で、ほかの接続先は`E2E_CHANNEL_LAYER_URL`で渡します。配信はValkeyのPub/Subで、DBの番号では分かれないので、channel layerのprefixを`e2e`にして開発のDjangoと配信が混ざらないようにしています。
   3. `make e2e`を実行します。Playwright（`frontend/playwright.config.ts`の`webServer`）が次の2つを起動し、テストが終わると止めます。
      - Django（`http://127.0.0.1:8001`、設定は`config.settings.e2e`）。WebSocketを受けるため、`runserver`ではなくASGIのサーバー（uvicorn）で動かします。起動の前に`manage.py prepare_e2e`が、E2EのDBがなければ作り、マイグレーションを適用し、テストの利用者`e2e-alice`、`e2e-bob`、`e2e-carol`、`e2e-dave`を作ります。`e2e-dave`はプロフィールの画面のテストだけが使います。このテストは表示名を変えるので、ほかのテストと利用者を分けています。
      - 画面をビルドして配信する`vite preview`（`http://localhost:4173`）。`/api`へのリクエストと`/ws`のWebSocketは8001番のDjangoに転送します。画面とAPIが同じオリジンになるので、セッションCookieとCSRFトークンがそのまま使えます。
   - E2EのDBは開発に使うDBと分けます。既定は`postgres://postgres:postgres@localhost:5432/e2e`で、ほかの接続先は`E2E_DATABASE_URL`で渡します（例：`E2E_DATABASE_URL=postgres://postgres:postgres@localhost:5433/e2e make e2e`）。`DATABASE_URL`はE2Eでは使いません。
   - テストの利用者のパスワードは公開してよいテスト用の固定の値で、`frontend/e2e/users.ts`にあります。E2EのDBのほかでは使いません。
   - `make e2e`は何度動かしても構いません。DBと利用者がすでにあれば、そのまま使います。テストが作るルームは名前に時刻を付けて毎回別のものにします。
   - Playwrightは8001番と4173番で動いているサーバーを使い回しません。手元でもCIでも、どちらかのポートが使われていると`make e2e`は失敗します。`make run`（8000番）は止めなくて構いませんが、`vite preview`などで4173番を使っているときは、止めてから動かします。
   - 結果のレポートは`frontend/playwright-report/`に出ます。`frontend/`で`pnpm exec playwright show-report`を実行すると、ブラウザで見られます。
9. APIを変えたら、リポジトリ直下で`make api`を実行します。`api/openapi.yaml`を出力し、フロントエンドの型（`frontend/src/api/schema.d.ts`）を作り直します。リクエストの本文は`RoomRequest`、レスポンスは`Room`のように別の型になります。

## Makefileの分け方

| ファイル | 中身 |
|---|---|
| `Makefile` | リポジトリ全体の入口。`make lint`などは各サービスのMakefileの同じ名前の入口を呼ぶ |
| `mk/common.mk` | すべてのMakefileが読み込む。`help`、`ENV`の検査（`stg`か`prd`）、コミットのハッシュ |
| `mk/python.mk`、`mk/pnpm.mk` | 言語ごとの`setup`、`lint`、`fix`、`test` |
| `mk/aws.mk` | ECRへのイメージの登録（`release-image ENV=stg`）と、Parameter Storeのイメージのタグ。AWSのアカウントIDは書かず、ログイン中のプロファイルから引く |
| `mk/lambda.mk` | Lambdaのコンテナイメージを手元で起動して呼ぶ入口（`run-local`、`invoke-local`） |
| `backend/Makefile`、`frontend/Makefile` | 上の`.mk`をincludeし、サービスに固有の入口（`migrate`、`schema`、`gen-api`、`e2e`など）を足す |
| `backend/ops/step-functions/*/Makefile` | 添付の処理のLambdaごとの入口。`mk/python.mk`、`mk/aws.mk`、`mk/lambda.mk`をincludeする。リポジトリ直下の`*-step-functions`の入口がすべてのフォルダを順に呼ぶ |
| `backend/ops/avatar/*/Makefile` | プロフィール画像のLambdaごとの入口。`mk/python.mk`、`mk/aws.mk`、`mk/lambda.mk`をincludeする。リポジトリ直下の`*-avatar`の入口がすべてのフォルダを順に呼ぶ |

サービスを足すときは、次の3つを行います。

1. そのディレクトリにMakefileを置き、先頭で`ROOT_DIR := ../`と`include $(ROOT_DIR)mk/python.mk`のように読み込みます。入口の名前は`setup`、`lint`、`fix`、`test`にそろえます。
2. リポジトリ直下の`Makefile`の`SERVICES`にサービス名を足します。
3. 同じ`Makefile`に`setup-<サービス名>`、`fix-<サービス名>`、`lint-<サービス名>`、`test-<サービス名>`の入口を足し、それぞれ`$(MAKE) -C <サービス名> <入口>`を呼びます。backendとfrontendの入口と同じ形です。

2と3を忘れると、リポジトリ直下の`make test`はそのサービスを飛ばしたまま成功します。
