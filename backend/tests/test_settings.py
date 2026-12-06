import importlib
import socket
import sys

import pytest
from django.core.management import call_command

from config.settings.base import redis_channel_layers


def test_system_check_passes():
    call_command("check", fail_level="WARNING")


def load_settings(monkeypatch: pytest.MonkeyPatch, module: str, **env: str):
    """環境変数を差し替えて設定のモジュールを読み込む。Django の設定（settings）は変えない。"""
    monkeypatch.delenv("CHANNEL_LAYER_URL", raising=False)
    monkeypatch.delenv("E2E_CHANNEL_LAYER_URL", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    for name in ("config.settings.local", "config.settings.e2e"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    return importlib.import_module(module)


def channel_layer_addresses(settings_module) -> list[str]:
    hosts = settings_module.CHANNEL_LAYERS["default"]["CONFIG"]["hosts"]
    return [host["address"] for host in hosts]


def channel_layer_prefix(settings_module) -> str:
    return settings_module.CHANNEL_LAYERS["default"]["CONFIG"]["prefix"]


def test_local_uses_compose_valkey_by_default(monkeypatch):
    local = load_settings(monkeypatch, "config.settings.local")

    assert channel_layer_addresses(local) == ["redis://127.0.0.1:6379/0"]


def test_local_uses_pubsub_channel_layer(monkeypatch):
    local = load_settings(monkeypatch, "config.settings.local")

    assert (
        local.CHANNEL_LAYERS["default"]["BACKEND"]
        == "channels_redis.pubsub.RedisPubSubChannelLayer"
    )
    assert channel_layer_prefix(local) == "asgi"


def test_local_reads_channel_layer_url(monkeypatch):
    local = load_settings(
        monkeypatch, "config.settings.local", CHANNEL_LAYER_URL="redis://127.0.0.1:6380/1"
    )

    assert channel_layer_addresses(local) == ["redis://127.0.0.1:6380/1"]


def test_e2e_uses_another_prefix_than_local(monkeypatch):
    local = load_settings(monkeypatch, "config.settings.local")
    e2e = load_settings(monkeypatch, "config.settings.e2e")

    assert channel_layer_addresses(e2e) == ["redis://127.0.0.1:6379/0"]
    assert channel_layer_prefix(e2e) == "e2e"
    assert channel_layer_prefix(e2e) != channel_layer_prefix(local)


@pytest.mark.skipif(not hasattr(socket, "TCP_USER_TIMEOUT"), reason="TCP_USER_TIMEOUT のない OS")
def test_channel_layer_drops_unacknowledged_connection():
    (host,) = redis_channel_layers("redis://127.0.0.1:6379/0")["default"]["CONFIG"]["hosts"]

    assert host["health_check_interval"] == 30
    assert host["socket_keepalive"] is True
    assert host["socket_keepalive_options"] == {socket.TCP_USER_TIMEOUT: 30_000}


def test_e2e_reads_e2e_channel_layer_url(monkeypatch):
    e2e = load_settings(
        monkeypatch, "config.settings.e2e", E2E_CHANNEL_LAYER_URL="redis://127.0.0.1:6380/2"
    )

    assert channel_layer_addresses(e2e) == ["redis://127.0.0.1:6380/2"]
