"""開発者の PC の設定。"""

import os

import dj_database_url

from config.settings.base import *  # noqa: F403
from config.settings.base import redis_channel_layers

DEBUG = True

SECRET_KEY = "local-only-secret-key-not-used-in-deployed-environments"

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# 接続先は docker-compose.yml の PostgreSQL。ポートを変えたときは DATABASE_URL で渡す
DATABASES = {
    "default": dj_database_url.config(
        default="postgres://postgres:postgres@localhost:5432/postgres",
    ),
}

# 接続先は docker-compose.yml の Valkey。ポートを変えたときは CHANNEL_LAYER_URL で渡す
CHANNEL_LAYERS = redis_channel_layers(
    os.environ.get("CHANNEL_LAYER_URL", "").strip() or "redis://127.0.0.1:6379/0"
)

# Vite の開発サーバー（5173番）と vite preview（4173番）、Django に直接つなぐとき
WEBSOCKET_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:4173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]
