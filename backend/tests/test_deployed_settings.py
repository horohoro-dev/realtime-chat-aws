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


@pytest.fixture
def load_deployed(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ModuleType]:
    """環境変数を差し替えて設定のモジュールを読み込む。Django の設定（settings）は変えない。"""

    def load(**env: str) -> ModuleType:
        for name in [*REQUIRED_ENV, "CSRF_TRUSTED_ORIGINS"]:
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
    assert settings.DATABASES["default"]["CONN_MAX_AGE"] == 60
    assert settings.DATABASES["default"]["CONN_HEALTH_CHECKS"] is True
    assert settings.DATABASES["default"]["OPTIONS"]["sslmode"] == "require"


def test_csrf_trusted_origins_is_optional(load_deployed):
    settings = load_deployed(**REQUIRED_ENV)

    assert settings.CSRF_TRUSTED_ORIGINS == []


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
