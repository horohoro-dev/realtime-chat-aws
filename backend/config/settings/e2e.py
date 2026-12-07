"""Playwright の E2E テストで動かす開発サーバーの設定。"""

import os

import dj_database_url

from config.settings.base import redis_channel_layers
from config.settings.local import *  # noqa: F403  設定の継承は Django の慣習
from config.settings.local import INSTALLED_APPS

INSTALLED_APPS = [*INSTALLED_APPS, "apps.e2e"]

# E2E テストはルームと利用者を作るので、開発に使う DB と分ける。
# DB がなければ manage.py prepare_e2e が作る
DATABASES = {
    "default": dj_database_url.config(
        env="E2E_DATABASE_URL",
        default="postgres://postgres:postgres@localhost:5432/e2e",
    ),
}

# 配信のグループ名はルームと利用者の id から作る。開発の Django と同じ Valkey を使うと、
# id の同じルームと利用者の間でメッセージと「接続を閉じる」知らせが混ざるので、prefix を分ける。
# Pub/Sub は DB の番号では分かれない
CHANNEL_LAYERS = redis_channel_layers(
    os.environ.get("E2E_CHANNEL_LAYER_URL", "").strip() or "redis://127.0.0.1:6379/0",
    prefix="e2e",
)
