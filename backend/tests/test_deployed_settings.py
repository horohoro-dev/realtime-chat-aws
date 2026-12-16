import importlib
import sys
from collections.abc import Callable, Iterator
from types import ModuleType

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.test import Client
from django.urls import clear_url_caches

from config import urls

MODULE = "config.settings.deployed"

REQUIRED_ENV = {
    "SECRET_KEY": "test-only-deployed-secret-key",
    "ALLOWED_HOSTS": "api.example.com, api2.example.com",
    "DATABASE_URL": "postgres://app:password@db.example.com:5432/chat",
}

COGNITO_ENV = {
    "APP_ORIGIN": "https://example.com/",
    "COGNITO_ISSUER": "https://cognito-idp.ap-northeast-1.amazonaws.com/ap-northeast-1_test",
    "COGNITO_DOMAIN_URL": "https://auth.example.com/",
    "COGNITO_CLIENT_ID": "test-client-id",
    "COGNITO_CLIENT_SECRET": "test-client-secret",
}

DB_PARTS_ENV = {
    "DB_HOST": "db.example.com",
    "DB_NAME": "chat",
    "DB_USER": "app",
    "DB_PASSWORD": "p@ss:w/rd#?",
}

IAM_AUTH_ENV = {
    "DB_IAM_AUTH": "true",
    "DB_HOST": "db.example.com",
    "DB_NAME": "chat",
    "DB_USER": "rc_app",
    "AWS_REGION": "ap-northeast-1",
}

ENV_WITHOUT_DATABASE_URL = {
    name: value for name, value in REQUIRED_ENV.items() if name != "DATABASE_URL"
}


@pytest.fixture
def load_deployed(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ModuleType]:
    """環境変数を差し替えて設定のモジュールを読み込む。Django の設定（settings）は変えない。"""

    def load(**env: str) -> ModuleType:
        for name in [
            *REQUIRED_ENV,
            *COGNITO_ENV,
            *DB_PARTS_ENV,
            *IAM_AUTH_ENV,
            "DB_PORT",
            "CSRF_TRUSTED_ORIGINS",
            "CHANNEL_LAYER_URL",
            "ATTACHMENTS_BUCKET",
            "ATTACHMENTS_STATE_MACHINE_ARN",
            "AVATAR_FUNCTION_NAME",
            "AWS_REGION",
            "INTERNAL_API_TOKEN",
        ]:
            monkeypatch.delenv(name, raising=False)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        monkeypatch.delitem(sys.modules, MODULE, raising=False)
        return importlib.import_module(MODULE)

    return load


def test_reads_values_from_env(load_deployed):
    settings = load_deployed(
        **REQUIRED_ENV,
        CSRF_TRUSTED_ORIGINS="https://example.com,https://www.example.com",
    )

    assert settings.DEBUG is False
    assert settings.SECRET_KEY == "test-only-deployed-secret-key"
    assert settings.ALLOWED_HOSTS == ["api.example.com", "api2.example.com"]
    assert settings.CSRF_TRUSTED_ORIGINS == ["https://example.com", "https://www.example.com"]
    assert settings.DATABASES["default"]["HOST"] == "db.example.com"
    assert settings.DATABASES["default"]["NAME"] == "chat"
    assert settings.DATABASES["default"]["CONN_MAX_AGE"] == 0
    assert settings.DATABASES["default"]["CONN_HEALTH_CHECKS"] is True
    assert settings.DATABASES["default"]["OPTIONS"]["sslmode"] == "require"


def test_reads_cognito_settings_from_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV, **COGNITO_ENV)

    assert settings.DEV_LOGIN_ENABLED is False
    assert settings.COGNITO == {
        "APP_ORIGIN": "https://example.com",
        "ISSUER": "https://cognito-idp.ap-northeast-1.amazonaws.com/ap-northeast-1_test",
        "DOMAIN_URL": "https://auth.example.com",
        "CLIENT_ID": "test-client-id",
        "CLIENT_SECRET": "test-client-secret",
    }


def test_cognito_settings_are_none_without_cognito_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV)

    assert settings.COGNITO is None


@pytest.mark.parametrize("missing", list(COGNITO_ENV))
def test_partial_cognito_env_fails(load_deployed, missing):
    env = {name: value for name, value in COGNITO_ENV.items() if name != missing}

    with pytest.raises(ImproperlyConfigured, match=missing):
        load_deployed(**REQUIRED_ENV, **env)


def test_csrf_trusted_origins_is_optional(load_deployed):
    settings = load_deployed(**REQUIRED_ENV)

    assert settings.CSRF_TRUSTED_ORIGINS == []


def test_websocket_allows_only_app_origin(load_deployed):
    settings = load_deployed(**REQUIRED_ENV, **COGNITO_ENV)

    assert settings.WEBSOCKET_ALLOWED_ORIGINS == ["https://example.com"]


def test_websocket_allows_no_origin_without_cognito_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV)

    assert settings.WEBSOCKET_ALLOWED_ORIGINS == []


def test_reads_channel_layer_url_from_env(load_deployed):
    url = "rediss://cache.example.com:6379"
    settings = load_deployed(**REQUIRED_ENV, CHANNEL_LAYER_URL=f" {url} ")
    layer = settings.CHANNEL_LAYERS["default"]

    assert layer["BACKEND"] == "channels_redis.pubsub.RedisPubSubChannelLayer"
    assert [host["address"] for host in layer["CONFIG"]["hosts"]] == [url]


@pytest.mark.parametrize("value", [None, "", "  "])
def test_channel_layers_are_empty_without_channel_layer_url(load_deployed, value):
    env = {} if value is None else {"CHANNEL_LAYER_URL": value}

    settings = load_deployed(**REQUIRED_ENV, **env)

    assert settings.CHANNEL_LAYERS == {}


def test_reads_attachments_settings_from_env(load_deployed):
    arn = "arn:aws:states:ap-northeast-1:123456789012:stateMachine:rc-attachments-stg"
    settings = load_deployed(
        **REQUIRED_ENV,
        ATTACHMENTS_BUCKET=" rc-attachments-stg ",
        ATTACHMENTS_STATE_MACHINE_ARN=arn,
        AVATAR_FUNCTION_NAME=" rc-avatar-image-stg ",
        AWS_REGION="ap-northeast-1",
    )

    assert settings.ATTACHMENTS_BUCKET == "rc-attachments-stg"
    assert arn == settings.ATTACHMENTS_STATE_MACHINE_ARN
    assert settings.AVATAR_FUNCTION_NAME == "rc-avatar-image-stg"
    assert settings.AWS_REGION == "ap-northeast-1"


def test_attachments_settings_are_empty_without_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV)

    assert settings.ATTACHMENTS_BUCKET == ""
    assert settings.ATTACHMENTS_STATE_MACHINE_ARN == ""
    assert settings.AVATAR_FUNCTION_NAME == ""
    assert settings.AWS_REGION is None


def test_reads_internal_api_token_from_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV, INTERNAL_API_TOKEN=" test-internal-token ")

    assert settings.INTERNAL_API_TOKEN == "test-internal-token"


def test_internal_api_token_is_empty_without_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV)

    assert settings.INTERNAL_API_TOKEN == ""


def test_channel_layer_url_without_tls_fails(load_deployed):
    with pytest.raises(ImproperlyConfigured, match="CHANNEL_LAYER_URL"):
        load_deployed(**REQUIRED_ENV, CHANNEL_LAYER_URL="redis://cache.example.com:6379")


@pytest.mark.parametrize("missing", list(REQUIRED_ENV))
def test_missing_required_env_fails(load_deployed, missing):
    env = {name: value for name, value in REQUIRED_ENV.items() if name != missing}

    with pytest.raises(ImproperlyConfigured, match=missing):
        load_deployed(**env)


@pytest.mark.parametrize("sslmode", ["verify-ca", "verify-full"])
def test_keeps_stricter_sslmode_from_database_url(load_deployed, sslmode):
    url = f"{REQUIRED_ENV['DATABASE_URL']}?sslmode={sslmode}"
    settings = load_deployed(**{**REQUIRED_ENV, "DATABASE_URL": url})

    assert settings.DATABASES["default"]["OPTIONS"]["sslmode"] == sslmode


@pytest.mark.parametrize("sslmode", ["disable", "allow", "prefer"])
def test_sslmode_without_tls_fails(load_deployed, sslmode):
    url = f"{REQUIRED_ENV['DATABASE_URL']}?sslmode={sslmode}"

    with pytest.raises(ImproperlyConfigured, match="sslmode"):
        load_deployed(**{**REQUIRED_ENV, "DATABASE_URL": url})


@pytest.mark.parametrize("value", ["", "  ", ","])
def test_blank_allowed_hosts_fails(load_deployed, value):
    with pytest.raises(ImproperlyConfigured, match="ALLOWED_HOSTS"):
        load_deployed(**{**REQUIRED_ENV, "ALLOWED_HOSTS": value})


def test_builds_database_config_from_db_env(load_deployed):
    settings = load_deployed(**ENV_WITHOUT_DATABASE_URL, **DB_PARTS_ENV, DB_PORT="6543")
    db = settings.DATABASES["default"]

    assert db["ENGINE"] == "django.db.backends.postgresql"
    assert db["HOST"] == "db.example.com"
    assert db["PORT"] == "6543"
    assert db["NAME"] == "chat"
    assert db["USER"] == "app"
    assert db["PASSWORD"] == "p@ss:w/rd#?"
    assert db["CONN_MAX_AGE"] == 0
    assert db["CONN_HEALTH_CHECKS"] is True
    assert db["OPTIONS"]["sslmode"] == "require"


def test_db_port_defaults_to_5432(load_deployed):
    settings = load_deployed(**ENV_WITHOUT_DATABASE_URL, **DB_PARTS_ENV)

    assert settings.DATABASES["default"]["PORT"] == "5432"


def test_database_url_wins_over_db_env(load_deployed):
    settings = load_deployed(**REQUIRED_ENV, **{**DB_PARTS_ENV, "DB_HOST": "other.example.com"})

    assert settings.DATABASES["default"]["HOST"] == "db.example.com"


@pytest.mark.parametrize("missing", list(DB_PARTS_ENV))
def test_missing_db_env_fails(load_deployed, missing):
    db_env = {name: value for name, value in DB_PARTS_ENV.items() if name != missing}

    with pytest.raises(ImproperlyConfigured, match=missing):
        load_deployed(**ENV_WITHOUT_DATABASE_URL, **db_env)


def test_builds_iam_auth_database_config(load_deployed):
    settings = load_deployed(**ENV_WITHOUT_DATABASE_URL, **IAM_AUTH_ENV)
    db = settings.DATABASES["default"]

    assert db["ENGINE"] == "apps.database.backends.iam_postgresql"
    assert db["HOST"] == "db.example.com"
    assert db["PORT"] == "5432"
    assert db["NAME"] == "chat"
    assert db["USER"] == "rc_app"
    assert db["AWS_REGION"] == "ap-northeast-1"
    assert "PASSWORD" not in db
    assert db["OPTIONS"]["sslmode"] == "require"


@pytest.mark.parametrize("missing", ["DB_HOST", "DB_NAME", "DB_USER", "AWS_REGION"])
def test_missing_iam_auth_env_fails(load_deployed, missing):
    env = {name: value for name, value in IAM_AUTH_ENV.items() if name != missing}

    with pytest.raises(ImproperlyConfigured, match=missing):
        load_deployed(**ENV_WITHOUT_DATABASE_URL, **env)


def test_iam_auth_false_uses_password(load_deployed):
    settings = load_deployed(**ENV_WITHOUT_DATABASE_URL, **DB_PARTS_ENV, DB_IAM_AUTH="false")

    assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"


def test_invalid_iam_auth_value_fails(load_deployed):
    with pytest.raises(ImproperlyConfigured, match="DB_IAM_AUTH"):
        load_deployed(**ENV_WITHOUT_DATABASE_URL, **{**IAM_AUTH_ENV, "DB_IAM_AUTH": "yes"})


@pytest.mark.parametrize(
    ("host", "secure"),
    [("10.0.1.23:8000", False), ("10.0.1.23", False), ("api.example.com", True)],
)
@pytest.mark.parametrize("method", ["get", "head"])
def test_health_check_returns_200_for_any_host(settings, host, secure, method):
    settings.SECURE_SSL_REDIRECT = True
    settings.ALLOWED_HOSTS = ["api.example.com"]

    response = getattr(Client(), method)("/api/health/", HTTP_HOST=host, secure=secure)

    assert response.status_code == 200


def test_health_check_body(settings):
    settings.SECURE_SSL_REDIRECT = True
    settings.ALLOWED_HOSTS = ["api.example.com"]

    response = Client().get("/api/health/", HTTP_HOST="10.0.1.23:8000")

    assert response.json() == {"status": "ok"}


def test_other_paths_are_redirected_to_https(settings):
    settings.SECURE_SSL_REDIRECT = True
    settings.ALLOWED_HOSTS = ["api.example.com"]

    response = Client().get("/api/me/", HTTP_HOST="api.example.com")

    assert response.status_code == 301
    assert response["Location"] == "https://api.example.com/api/me/"


@pytest.mark.parametrize("secure", [False, True])
def test_other_paths_reject_unknown_host(settings, secure):
    settings.SECURE_SSL_REDIRECT = True
    settings.ALLOWED_HOSTS = ["api.example.com"]

    response = Client().get("/api/me/", HTTP_HOST="10.0.1.23:8000", secure=secure)

    assert response.status_code == 400


@pytest.fixture
def build_urls(settings) -> Iterator[Callable[..., None]]:
    """DEV_LOGIN_ENABLED の値で config.urls を組み立て直す。終わると元の値で組み立て直す。"""
    original = settings.DEV_LOGIN_ENABLED

    def reload_urls() -> None:
        importlib.reload(urls)
        clear_url_caches()

    def build(*, dev_login_enabled: bool) -> None:
        settings.DEV_LOGIN_ENABLED = dev_login_enabled
        reload_urls()

    yield build
    settings.DEV_LOGIN_ENABLED = original
    reload_urls()


def test_deployed_disables_dev_login(load_deployed):
    assert load_deployed(**REQUIRED_ENV).DEV_LOGIN_ENABLED is False


@pytest.mark.django_db
def test_deployed_urls_exclude_admin_and_login(load_deployed, build_urls):
    build_urls(dev_login_enabled=load_deployed(**REQUIRED_ENV).DEV_LOGIN_ENABLED)
    client = Client()

    assert client.get("/admin/").status_code == 404
    assert client.get("/admin/login/").status_code == 404
    assert client.get("/api/auth/login/").status_code == 404
    assert client.get("/api/me/").status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("path", ["/admin/login/", "/api/auth/login/"])
def test_test_settings_include_admin_and_login(settings, build_urls, path):
    assert settings.DEV_LOGIN_ENABLED is True
    build_urls(dev_login_enabled=settings.DEV_LOGIN_ENABLED)

    assert Client().get(path).status_code == 200
