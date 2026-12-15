"""環境に共通の設定。環境ごとの差は local.py と test.py で上書きする。"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

ALLOWED_HOSTS: list[str] = []

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "apps.accounts",
    "apps.database",
    "apps.rooms",
]

MIDDLEWARE = [
    "config.middleware.HealthCheckMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

# True のとき、/admin/ と /api/auth/（ユーザー名とパスワードのログイン）を URL に含める
DEV_LOGIN_ENABLED = True

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

ASGI_APPLICATION = "config.asgi.application"

# WebSocket の接続を許す Origin（例：https://example.com）。
# ここにない Origin と、Origin のない接続は拒む
WEBSOCKET_ALLOWED_ORIGINS: list[str] = []

# WebSocket の接続は、この秒数で閉じる。画面がつなぎ直すときに、セッションと所属を確かめ直す
WEBSOCKET_MAX_AGE_SECONDS = 60 * 60

# 空のとき WebSocket の接続を拒み、メッセージの配信もしない。HTTP の API は動く
CHANNEL_LAYERS: dict[str, dict] = {}

# Valkey の Pub/Sub で配信する。複数のキーをまたぐ命令を使わないので、
# クラスターモードだけの ElastiCache Serverless でも動く（docs/adr/0007）。
# 配信はキーに残らず、購読しているタスクにだけ届く
REDIS_CHANNEL_LAYER_BACKEND = "channels_redis.pubsub.RedisPubSubChannelLayer"


def redis_channel_layers(url: str, prefix: str = "asgi") -> dict[str, dict]:
    """Valkey（redis:// か rediss:// の URL）を使う CHANNEL_LAYERS を返す。

    Pub/Sub のチャンネルは URL の DB の番号で分かれない。同じ Valkey を使う環境の間で
    配信を分けるときは、prefix を変える。
    """
    host = {
        "address": url,
        # 接続先に届かないときや応答がないとき、メッセージの送信の応答を待たせ続けない。
        # 受信は 0.1 秒ごとに問い合わせるので、配信がない間もこの時間では切れない
        "socket_connect_timeout": 5,
        "socket_timeout": 15,
        # 購読の接続は Valkey へ何も送らないので、相手が応答しなくなっても切れず、
        # 配信が止まったままになる。この秒数ごとに PING を送り、TCP の再送が
        # あきらめられたとき（Linux の既定で約15分）に切れて、つなぎ直す
        "health_check_interval": 30,
    }
    return {
        "default": {
            "BACKEND": REDIS_CHANNEL_LAYER_BACKEND,
            "CONFIG": {"hosts": [host], "prefix": prefix},
        }
    }


# 添付ファイルを置く S3 のバケットの名前と、添付ファイルを処理する Step Functions の
# ステートマシンの ARN。どちらかが空のとき、添付ファイルを受け付けない
ATTACHMENTS_BUCKET = ""
ATTACHMENTS_STATE_MACHINE_ARN = ""

# プロフィール画像を処理する Lambda の関数の名前。ATTACHMENTS_BUCKET と両方あるときだけ、
# プロフィール画像を変えられる
AVATAR_FUNCTION_NAME = ""

# 添付の処理の結果と検査の結果を受ける内部の API（/api/internal/attachments/results/、
# /api/internal/attachments/scan-results/）が、ヘッダー X-Internal-Token と比べる値。
# 空のとき、これらの API は 404 を返す
INTERNAL_API_TOKEN = ""

# S3、Step Functions、Lambda を呼ぶリージョン。
# None のときは boto3 の既定（AWS_DEFAULT_REGION など）に従う
AWS_REGION: str | None = None

# apps の INFO 以上のログを標準エラーに出す。ECS では CloudWatch Logs に送られる
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {"format": "[{asctime}] [{levelname}] {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "default"},
    },
    "loggers": {
        "apps": {"handlers": ["console"], "level": "INFO"},
    },
}


AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ja"
TIME_ZONE = "Asia/Tokyo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"

# /api/auth/login/ に next を付けずにログインしたときの遷移先
LOGIN_REDIRECT_URL = "/api/me/"

# Cognito（OIDC）のログインの設定。DEV_LOGIN_ENABLED が False のとき、/api/login/ が使う。
# キーは apps.accounts.oidc.CognitoSettings の項目と同じ
COGNITO: dict[str, str] | None = None

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "realtime-chat-aws API",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # リクエストの本文を Room と RoomRequest のように別の型にする。
    # 分けないと read_only の項目（id など）が、送る側の型にも必須の項目として入る
    "COMPONENT_SPLIT_REQUEST": True,
    # 同じ名前の項目（status、content_type）の選択肢が複数あるので、型の名前を決めておく
    "ENUM_NAME_OVERRIDES": {
        "StatusEnum": "apps.rooms.serializers.PUBLIC_ATTACHMENT_STATUS_CHOICES",
        "ContentTypeEnum": "apps.rooms.attachments.CONTENT_TYPE_RULES",
        "AvatarStatusEnum": "apps.accounts.models.AvatarStatus",
        "AvatarContentTypeEnum": "apps.accounts.avatars.CONTENT_TYPES",
    },
}
