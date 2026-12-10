import asyncio
import json
import logging
from typing import Any, override

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from apps.rooms.realtime import message_for_viewer, room_group_name, user_group_name
from apps.rooms.views import member_rooms

logger = logging.getLogger(__name__)


@database_sync_to_async
def _can_join(user, room_id: int) -> bool:
    """HTTP の API と同じく、利用者名を決めたルームのメンバーだけを通す。"""
    if not (user.is_authenticated and user.is_active and user.username_chosen):
        return False
    return member_rooms(user).filter(pk=room_id).exists()


class RoomConsumer(AsyncWebsocketConsumer):
    """ルームの新しいメッセージと、添付の状態が変わったメッセージを送る。
    画面からは ping だけを受ける。

    認証と所属は、つなぐときに確かめる。つないだ後は、次のときに接続を閉じる。
    - ログアウトしたとき、ルームのメンバーから外されたとき（apps/rooms/signals.py が知らせる）
    - WEBSOCKET_MAX_AGE_SECONDS がたったとき。セッションの期限切れなど、知らせのない変化は、
      画面がつなぎ直すときの確認で反映する
    """

    groups_joined: tuple[str, ...] = ()
    expiry: asyncio.Task | None = None

    async def connect(self) -> None:
        user = self.scope["user"]
        room_id = self.scope["url_route"]["kwargs"]["room_id"]
        if self.channel_layer is None or not user.is_authenticated:
            await self.close()
            return
        # 所属を確かめる前にグループに入る。
        # 確かめた直後にメンバーから外されても、閉じる知らせを受け取れる
        groups = (room_group_name(room_id), user_group_name(user.id))
        for group in groups:
            await self.channel_layer.group_add(group, self.channel_name)
        if not await _can_join(user, room_id):
            for group in groups:
                await self.channel_layer.group_discard(group, self.channel_name)
            await self.close()
            return
        self.groups_joined = groups
        await self.accept()
        self.expiry = asyncio.create_task(self._close_after(settings.WEBSOCKET_MAX_AGE_SECONDS))
        logger.info("WebSocket の接続: user_id=%s room_id=%s", user.id, room_id)

    async def _close_after(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        await self.close()

    async def disconnect(self, code: int) -> None:
        if self.expiry is not None:
            self.expiry.cancel()
        if not self.groups_joined:
            return
        for group in self.groups_joined:
            await self.channel_layer.group_discard(group, self.channel_name)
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
            await self.send(text_data=json.dumps({"type": "pong"}))

    async def _send_message(self, message_type: str, event: dict[str, Any]) -> None:
        """つないでいる人に返す形に絞って送る。返すものがなければ送らない。"""
        message = message_for_viewer(event, self.scope["user"].id)
        if message is None:
            return
        await self.send(
            text_data=json.dumps({"type": message_type, "message": message}, ensure_ascii=False)
        )

    async def chat_message(self, event: dict[str, Any]) -> None:
        await self._send_message("message", event)

    async def chat_message_updated(self, event: dict[str, Any]) -> None:
        await self._send_message("message.updated", event)

    async def connections_close(self, event: dict[str, Any]) -> None:
        room_id = event.get("room_id")
        if room_id is None or room_id == self.scope["url_route"]["kwargs"]["room_id"]:
            await self.close()
