# syntax=docker/dockerfile:1

# イメージはタグとダイジェストで固定する。更新は Dependabot（.github/dependabot.yml）が PR にする
FROM ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c AS uv

# build と runtime は同じイメージにする。.venv の python は、ベースイメージの /usr/local/bin/python3 を指す
FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS build

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS runtime

# ベースイメージが作られた後に出た Debian のセキュリティ更新を入れる。
# pip は実行に使わないので消す。pip が中に持つライブラリ（urllib3 など）も、脆弱性の検査の対象になる
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall --yes --root-user-action=ignore pip \
    && groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

# アプリのファイルの持ち主は root のままにし、実行する利用者（app）からは書き換えられないようにする
COPY --from=build /app/.venv /app/.venv
COPY manage.py ./
COPY config ./config
COPY apps ./apps

ENV PATH="/app/.venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=config.settings.deployed \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 10001:10001

EXPOSE 8000

# 起動に要る環境変数は config/settings/deployed.py の冒頭にある。
# gunicorn の制御用のソケットは、既定では $HOME の下に作られ、app の利用者には書けない。使わないので無効にする。
# HTTP の API と WebSocket を同じプロセスで受けるので、ワーカーを uvicorn にして ASGI で動かす
CMD ["gunicorn", "--worker-class", "uvicorn_worker.UvicornWorker", \
     "--bind", "0.0.0.0:8000", "--access-logfile", "-", "--no-control-socket", \
     "config.asgi:application"]
