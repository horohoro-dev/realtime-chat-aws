# backend

リアルタイムチャットの API（Django）です。

## 手元で動かす

リポジトリ直下で PostgreSQL と Valkey を起動します。5432番がほかで使われているときは、`POSTGRES_PORT` で手元のポートを変え、`DATABASE_URL` で接続先を渡します。Valkey は WebSocket の配信（Django Channels の channel layer）に使います。6379番がほかで使われているときは、`VALKEY_PORT` で手元のポートを変え、`CHANNEL_LAYER_URL`（例：`redis://127.0.0.1:6380/0`）で接続先を渡します。

```bash
docker compose up -d
```

`backend/` で依存を入れ、マイグレーションして起動します。

```bash
uv sync
```

```bash
uv run python manage.py migrate
```

```bash
uv run python manage.py runserver
```

`runserver` は WSGI で動き、WebSocket（`/ws/rooms/<room_id>/`）を受けません。WebSocket も受けるときは、ASGI のアプリ（`config/asgi.py`）を uvicorn で動かします（`make run-asgi` と同じ）。管理画面の CSS などの静的ファイルは配信しません。

```bash
uv run uvicorn config.asgi:application --reload --host 127.0.0.1 --port 8000
```

AWS の環境のイメージは、gunicorn のワーカーを uvicorn にして動かします（`Dockerfile` の `CMD`）。

## WebSocket

| 項目 | 内容 |
|---|---|
| パス | `/ws/rooms/<room_id>/` |
| 認証 | HTTP の API と同じセッションの Cookie |
| 拒む接続 | Origin が `WEBSOCKET_ALLOWED_ORIGINS` にないもの、Origin がないもの、ログインしていないもの、利用者名を決めていない利用者、ないルーム、メンバーでないルーム、channel layer がないとき（`CHANNEL_LAYERS` が空） |
| 受けるもの | `{"type": "ping"}` に `{"type": "pong"}` を返す。ほかは無視する |
| 送るもの | 送信の API（`POST /api/rooms/<room_id>/messages/`）で保存したメッセージを `{"type": "message", "message": <一覧の API の1件と同じ JSON>}` で送る |

| 設定 | `WEBSOCKET_ALLOWED_ORIGINS` | `CHANNEL_LAYERS` |
|---|---|---|
| `local.py` | `http://localhost:5173`、`http://localhost:4173`、`http://localhost:8000`、`http://127.0.0.1:8000` | Valkey。`CHANNEL_LAYER_URL`、なければ `redis://127.0.0.1:6379/0` |
| `test.py` | `https://app.example.test` | メモリ（`InMemoryChannelLayer`） |
| `e2e.py` | `local.py` と同じ | Valkey。`E2E_CHANNEL_LAYER_URL`、なければ `redis://127.0.0.1:6379/0`。prefix を `e2e` にして開発の Django と配信を分ける |
| `deployed.py` | `APP_ORIGIN` | Valkey。`CHANNEL_LAYER_URL`（`rediss://` だけ）。ないか空なら空にし、WebSocket を拒む |

## 設定ファイル

| ファイル | 使う場面 | 選ばれ方 |
|---|---|---|
| `config/settings/local.py` | 開発者の PC | `manage.py` の既定 |
| `config/settings/test.py` | 自動テスト | `pyproject.toml` の pytest の設定 |
| `config/settings/e2e.py` | E2E テスト（Playwright）の Django の開発サーバー。`local.py` に `apps.e2e`（`prepare_e2e` のコマンド）と E2E の DB を足す | `frontend/playwright.config.ts` の `webServer` |
| `config/settings/deployed.py` | AWS の環境（stg と prd）。`SECRET_KEY`、`ALLOWED_HOSTS`、`DATABASE_URL` を環境変数で渡す。どれかがないと起動しない。ほかの環境変数はファイルの冒頭にある | `Dockerfile` の `DJANGO_SETTINGS_MODULE` |

`DEV_LOGIN_ENABLED` は、仮のログイン（`/api/auth/`）と管理画面（`/admin/`）を URL に含めるかを決めます。`base.py` の既定は `True` で、`local`、`test`、`e2e` は含めます。`deployed.py` は `False` で、この2つの URL がなく 404 を返します。どちらもユーザー名とパスワードで入る画面で、試行回数の制限がないためです。

## イメージをビルドして起動する

AWS の環境で動かすイメージ（`Dockerfile`）を、手元で確かめる手順です。リポジトリ直下でビルドします。

```bash
docker build -t realtime-chat-aws-backend backend
```

環境変数を渡して起動します。値は手元で試すためだけのものにします。`SECRET_KEY` は50文字以上にしないと、`check --deploy` が警告を出します。

```bash
docker run --rm -p 8000:8000 \
  -e SECRET_KEY=local-only-secret-key-for-trying-the-image-0123456789 \
  -e ALLOWED_HOSTS=localhost \
  -e DATABASE_URL=postgres://postgres:postgres@host.docker.internal:5432/postgres \
  realtime-chat-aws-backend
```

イメージの設定は、https でないリクエストを https に転送します（301）。AWS では ALB が TLS を終端し、`X-Forwarded-Proto` のヘッダーを付けます。手元では、このヘッダーを付けてリクエストします。ログインしていなければ 403 が返ります。

```bash
curl -i -H 'X-Forwarded-Proto: https' http://localhost:8000/api/me/
```

Linux の Docker Engine で `host.docker.internal` を使うときは、`docker run` に `--add-host=host.docker.internal:host-gateway` を足します。

## 検査とテスト

リポジトリ直下で動かします。

```bash
make lint-backend test-backend
```
