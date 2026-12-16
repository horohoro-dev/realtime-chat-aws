"""AWS の環境（stg と prd）の設定。環境ごとの値は環境変数で渡す。

必須の環境変数：
- SECRET_KEY
- ALLOWED_HOSTS：カンマ区切り（例：api.example.com）
- DB の接続情報。次のどちらか。両方あるときは DATABASE_URL を使う
  - DATABASE_URL：postgres://利用者:パスワード@ホスト:ポート/DB名
  - DB_HOST、DB_NAME、DB_USER、DB_PASSWORD と、任意の DB_PORT（既定は 5432）。
    パスワードに URL で使えない文字があっても、そのまま渡せる
  - DB_IAM_AUTH=true のときは、DB_HOST、DB_NAME、DB_USER、AWS_REGION と、任意の DB_PORT。
    パスワードの代わりに、RDS の IAM 認証のトークンで接続する

任意の環境変数：
- CSRF_TRUSTED_ORIGINS：カンマ区切りのオリジン（例：https://example.com）
- Cognito（OIDC）のログイン。API では必須。リクエストを受けないマイグレーションのタスクでは省く。
  1つでも渡すときは、すべて渡す
  - APP_ORIGIN：画面のオリジン（例：https://example.com）。ログインとログアウトの後の戻り先になる
  - COGNITO_ISSUER：ID トークンの発行者
    （https://cognito-idp.<リージョン>.amazonaws.com/<プールの ID>）
  - COGNITO_DOMAIN_URL：マネージドログインの URL（例：https://auth.example.com）
  - COGNITO_CLIENT_ID、COGNITO_CLIENT_SECRET：アプリのクライアントの ID とシークレット
- CHANNEL_LAYER_URL：WebSocket の配信に使う Valkey の URL（rediss://ホスト:ポート）。
  ないか空のときは、WebSocket の接続を拒み、メッセージの配信をしない。HTTP の API は動く
- ATTACHMENTS_BUCKET、ATTACHMENTS_STATE_MACHINE_ARN：添付ファイルを置く S3 のバケットの名前と、
  添付ファイルを処理する Step Functions のステートマシンの ARN。どちらかがないか空のときは、
  添付ファイルを受け付けない
- AVATAR_FUNCTION_NAME：プロフィール画像を処理する Lambda の関数の名前。別名を付けて渡す
  （例：rc-avatar-image-stg:current）。
  ATTACHMENTS_BUCKET とこの値のどちらかがないか空のときは、プロフィール画像を変えられない
- AWS_REGION：S3、Step Functions、Lambda を呼ぶリージョン（例：ap-northeast-1）
- INTERNAL_API_TOKEN：添付の処理の結果と検査の結果を送る Lambda が、ヘッダー X-Internal-Token に
  付ける値。ないか空のときは、結果を受ける内部の API（/api/internal/attachments/results/、
  /api/internal/attachments/scan-results/）が 404 を返す

DB への接続は、どちらの渡し方でも TLS を必須にする（sslmode は require 以上）。
Valkey への接続も TLS を必須にする（rediss://）。
WebSocket の接続を許す Origin は APP_ORIGIN だけにする。
"""

import os

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

from config.settings.base import *  # noqa: F403  設定の継承は Django の慣習
from config.settings.base import redis_channel_layers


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

# settings.COGNITO のキーと、値を読む環境変数。URL の末尾の / は除く
_COGNITO_ENV = {
    "APP_ORIGIN": ("APP_ORIGIN", True),
    "ISSUER": ("COGNITO_ISSUER", True),
    "DOMAIN_URL": ("COGNITO_DOMAIN_URL", True),
    "CLIENT_ID": ("COGNITO_CLIENT_ID", False),
    "CLIENT_SECRET": ("COGNITO_CLIENT_SECRET", False),
}


def _cognito_config() -> dict[str, str] | None:
    if not any(os.environ.get(name, "").strip() for name, _ in _COGNITO_ENV.values()):
        return None
    config = {}
    for key, (name, is_url) in _COGNITO_ENV.items():
        value = _require_env(name)
        config[key] = value.rstrip("/") if is_url else value
    return config


COGNITO = _cognito_config()

WEBSOCKET_ALLOWED_ORIGINS = [COGNITO["APP_ORIGIN"]] if COGNITO else []


def _channel_layers() -> dict[str, dict]:
    url = os.environ.get("CHANNEL_LAYER_URL", "").strip()
    if not url:
        return {}
    if not url.startswith("rediss://"):
        msg = "環境変数 CHANNEL_LAYER_URL は rediss:// で始めてください"
        raise ImproperlyConfigured(msg)
    return redis_channel_layers(url)


CHANNEL_LAYERS = _channel_layers()

ATTACHMENTS_BUCKET = os.environ.get("ATTACHMENTS_BUCKET", "").strip()
ATTACHMENTS_STATE_MACHINE_ARN = os.environ.get("ATTACHMENTS_STATE_MACHINE_ARN", "").strip()
AVATAR_FUNCTION_NAME = os.environ.get("AVATAR_FUNCTION_NAME", "").strip()
AWS_REGION = os.environ.get("AWS_REGION", "").strip() or None
INTERNAL_API_TOKEN = os.environ.get("INTERNAL_API_TOKEN", "").strip()

_TLS_SSLMODES = {"require", "verify-ca", "verify-full"}

# ASGI（uvicorn のワーカー）では、Django の持続的な DB 接続を使えない。
# リクエストごとに接続し、終わったら閉じる
_CONN_MAX_AGE = 0


_DB_ENV_NAMES = ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASSWORD")


def _database_config_from_url(url: str) -> dict:
    """DATABASE_URL に sslmode がなければ require にする。"""
    config = dj_database_url.parse(url, conn_max_age=_CONN_MAX_AGE, conn_health_checks=True)
    options = config.setdefault("OPTIONS", {})
    sslmode = options.setdefault("sslmode", "require")
    if sslmode not in _TLS_SSLMODES:
        msg = f"DATABASE_URL の sslmode={sslmode} は TLS を必須にしません"
        raise ImproperlyConfigured(msg)
    return config


def _database_config_from_parts() -> dict:
    return {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": _require_env("DB_HOST"),
        "PORT": os.environ.get("DB_PORT", "").strip() or "5432",
        "NAME": _require_env("DB_NAME"),
        "USER": _require_env("DB_USER"),
        # パスワードは前後の空白も値の一部なので、strip しない
        "PASSWORD": os.environ.get("DB_PASSWORD") or _require_env("DB_PASSWORD"),
        "CONN_MAX_AGE": _CONN_MAX_AGE,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {"sslmode": "require"},
    }


def _database_config_with_iam_auth() -> dict:
    return {
        "ENGINE": "apps.database.backends.iam_postgresql",
        "HOST": _require_env("DB_HOST"),
        "PORT": os.environ.get("DB_PORT", "").strip() or "5432",
        "NAME": _require_env("DB_NAME"),
        "USER": _require_env("DB_USER"),
        "AWS_REGION": _require_env("AWS_REGION"),
        "CONN_MAX_AGE": _CONN_MAX_AGE,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": {"sslmode": "require"},
    }


def _iam_auth_enabled() -> bool:
    value = os.environ.get("DB_IAM_AUTH", "").strip().lower()
    if value in {"", "false"}:
        return False
    if value == "true":
        return True
    msg = f"環境変数 DB_IAM_AUTH は true か false にしてください（値：{value}）"
    raise ImproperlyConfigured(msg)


def _database_config() -> dict:
    url = os.environ.get("DATABASE_URL", "").strip()
    if url:
        return _database_config_from_url(url)
    if _iam_auth_enabled():
        return _database_config_with_iam_auth()
    if any(os.environ.get(name, "").strip() for name in _DB_ENV_NAMES):
        return _database_config_from_parts()
    msg = "環境変数 DATABASE_URL か、DB_HOST、DB_NAME、DB_USER、DB_PASSWORD が設定されていません"
    raise ImproperlyConfigured(msg)


DATABASES = {"default": _database_config()}

# ALB が TLS を終端し、http でコンテナに転送する。元の通信が https だったかは
# ALB が付ける X-Forwarded-Proto で判断する
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True

SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
