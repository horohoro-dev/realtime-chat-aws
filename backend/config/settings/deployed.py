"""AWS の環境（dev と prd）の設定。環境ごとの値は環境変数で渡す。

必須の環境変数：
- SECRET_KEY
- ALLOWED_HOSTS：カンマ区切り（例：api.example.com）
- DATABASE_URL：postgres://利用者:パスワード@ホスト:ポート/DB名

任意の環境変数：
- CSRF_TRUSTED_ORIGINS：カンマ区切りのオリジン（例：https://example.com）
"""

import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from config.settings.base import *  # noqa: F403  設定の継承は Django の慣習


def _require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        msg = f"環境変数 {name} が設定されていません"
        raise ImproperlyConfigured(msg)
    return value


def _split_comma(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _require_env_list(name: str) -> list[str]:
    items = _split_comma(_require_env(name))
    if not items:
        msg = f"環境変数 {name} に値がありません"
        raise ImproperlyConfigured(msg)
    return items


DEBUG = False

# ユーザー名とパスワードのログイン画面は、試行回数の制限がないので公開しない
DEV_LOGIN_ENABLED = False

SECRET_KEY = _require_env("SECRET_KEY")

ALLOWED_HOSTS = _require_env_list("ALLOWED_HOSTS")

CSRF_TRUSTED_ORIGINS = _split_comma(os.environ.get("CSRF_TRUSTED_ORIGINS", ""))

_TLS_SSLMODES = {"require", "verify-ca", "verify-full"}


def _database_config(url: str) -> dict:
    """DB への接続は TLS を必須にする。DATABASE_URL に sslmode がなければ require にする。"""
    config = dj_database_url.parse(url, conn_max_age=60, conn_health_checks=True)
    options = config.setdefault("OPTIONS", {})
    sslmode = options.setdefault("sslmode", "require")
    if sslmode not in _TLS_SSLMODES:
        msg = f"DATABASE_URL の sslmode={sslmode} は TLS を必須にしません"
        raise ImproperlyConfigured(msg)
    return config


DATABASES = {"default": _database_config(_require_env("DATABASE_URL"))}

# ALB が TLS を終端し、http でコンテナに転送する。元の通信が https だったかは
# ALB が付ける X-Forwarded-Proto で判断する
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
