import json
import logging
from typing import Any, override

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from apps.rooms.realtime import room_group_name
from apps.rooms.views import member_rooms

logger = logging.getLogger(__name__)


@database_sync_to_async
def _can_join(user, room_id: int) -> bool:
    """HTTP の API と同じく、利用者名を決めたルームのメンバーだけを通す。"""
    if not (user.is_authenticated and user.username_chosen):
        return False
    return member_rooms(user).filter(pk=room_id).exists()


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
            # グループへの登録は group_expiry（既定は1日）で切れるので、ping のたびに登録し直す
            if self.group_name is not None:
                await self.channel_layer.group_add(self.group_name, self.channel_name)
            await self.send(text_data=json.dumps({"type": "pong"}))

    async def chat_message(self, event: dict[str, Any]) -> None:
        await self.send(
            text_data=json.dumps(
                {"type": "message", "message": event["message"]}, ensure_ascii=False
            )
        )
