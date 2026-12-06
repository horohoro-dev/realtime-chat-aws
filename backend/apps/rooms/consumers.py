import json
import logging
from importlib import import_module
from typing import Any, override

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings
from django.contrib.auth import SESSION_KEY, get_user_model

from apps.rooms.realtime import room_group_name
from apps.rooms.views import member_rooms

logger = logging.getLogger(__name__)


def _is_member(user, room_id: int) -> bool:
    """HTTP の API と同じく、利用者名を決めたルームのメンバーだけを通す。"""
    if not (user.is_authenticated and user.is_active and user.username_chosen):
        return False
    return member_rooms(user).filter(pk=room_id).exists()


@database_sync_to_async
def _can_join(user, room_id: int) -> bool:
    return _is_member(user, room_id)


@database_sync_to_async
def _still_allowed(session_key: str | None, user_id: int, room_id: int) -> bool:
    """セッションがまだ有効で、同じ利用者がまだルームのメンバーかを DB で確かめる。

    接続の後のログアウト、セッションの期限切れ、ルームからの削除を、開いている接続に反映する。
    """
    if session_key is None:
        return False
    session = import_module(settings.SESSION_ENGINE).SessionStore(session_key)
    if session.get(SESSION_KEY) != str(user_id):
        return False
    user = get_user_model().objects.filter(pk=user_id).first()
    return user is not None and _is_member(user, room_id)


class RoomConsumer(AsyncWebsocketConsumer):
    """ルームの新しいメッセージを送る。画面からは ping だけを受ける。"""

    group_name: str | None = None

    async def connect(self) -> None:
        user = self.scope["user"]
        room_id = self.scope["url_route"]["kwargs"]["room_id"]
        if self.channel_layer is None or not await _can_join(user, room_id):
            await self.close()
            return
        self.group_name = room_group_name(room_id)
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        logger.info("WebSocket の接続: user_id=%s room_id=%s", user.id, room_id)

    async def disconnect(self, code: int) -> None:
        if self.group_name is None:
            return
        await self.channel_layer.group_discard(self.group_name, self.channel_name)
        logger.info(
            "WebSocket の切断: user_id=%s room_id=%s code=%s",
            self.scope["user"].id,
            self.scope["url_route"]["kwargs"]["room_id"],
            code,
        )

    @override
    async def receive(self, text_data: str | None = None, bytes_data: bytes | None = None) -> None:
        if text_data is None:
            return
        try:
            content = json.loads(text_data)
        except ValueError:
            return
        if isinstance(content, dict) and content.get("type") == "ping":
            if not await self._still_allowed():
                await self.close()
                return
            # グループへの登録は group_expiry（既定は1日）で切れるので、ping のたびに登録し直す
            if self.group_name is not None:
                await self.channel_layer.group_add(self.group_name, self.channel_name)
            await self.send(text_data=json.dumps({"type": "pong"}))

    async def _still_allowed(self) -> bool:
        return await _still_allowed(
            self.scope["session"].session_key,
            self.scope["user"].id,
            self.scope["url_route"]["kwargs"]["room_id"],
        )

    async def chat_message(self, event: dict[str, Any]) -> None:
        if not await self._still_allowed():
            await self.close()
            return
        await self.send(
            text_data=json.dumps(
                {"type": "message", "message": event["message"]}, ensure_ascii=False
            )
        )
