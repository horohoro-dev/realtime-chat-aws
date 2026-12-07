"""ASGI のアプリ。HTTP は Django に、/ws/ の WebSocket は Django Channels のコンシューマに渡す。"""

import os

from channels.generic.websocket import AsyncWebsocketConsumer
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.security.websocket import OriginValidator
from django.conf import settings
from django.core.asgi import get_asgi_application
from django.urls import re_path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

django_asgi_app = get_asgi_application()

from channels.auth import AuthMiddlewareStack  # noqa: E402  モデルを使うので Django の初期化の後に読む

from apps.rooms.routing import websocket_urlpatterns  # noqa: E402  同上


class RejectConsumer(AsyncWebsocketConsumer):
    """どの経路にも当たらない WebSocket の接続を拒む。"""

    async def connect(self) -> None:
        await self.close()


application = ProtocolTypeRouter(
    {
        "http": django_asgi_app,
        "websocket": OriginValidator(
            AuthMiddlewareStack(
                URLRouter([*websocket_urlpatterns, re_path(r"", RejectConsumer.as_asgi())])
            ),
            settings.WEBSOCKET_ALLOWED_ORIGINS,
        ),
    }
)
