"""ルームの WebSocket への配信と、開いている接続を閉じる知らせ。

配信する JSON は次の形。<メッセージ> は、メッセージの一覧の API が返す1件と同じ。
- 新しいメッセージ：{"type": "message", "message": <メッセージ>}
- 添付の状態が変わったメッセージ：{"type": "message.updated", "message": <メッセージ>}
"""

import logging
from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)

MESSAGE_EVENT_TYPE = "chat.message"
MESSAGE_UPDATED_EVENT_TYPE = "chat.message_updated"
CLOSE_EVENT_TYPE = "connections.close"


def room_group_name(room_id: int) -> str:
    return f"room.{room_id}"


def user_group_name(user_id: int) -> str:
    return f"user.{user_id}"


def _group_send(group: str, event: dict[str, Any]) -> None:
    """channel layer がなければ何もしない。送れなくても例外は出さず、ログに残す。"""
    try:
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(group, event)
    except Exception:
        logger.exception("channel layer に送れませんでした: group=%s", group)


def broadcast_message(room_id: int, message: dict[str, Any]) -> None:
    """ルームにつないでいる WebSocket にメッセージを配る。

    配れなくても、メッセージは保存済みで、画面はつなぎ直したときに一覧の API で取り直す。
    """
    _group_send(room_group_name(room_id), {"type": MESSAGE_EVENT_TYPE, "message": message})


def broadcast_message_updated(room_id: int, message: dict[str, Any]) -> None:
    """ルームにつないでいる WebSocket に、添付の状態が変わったメッセージを配る。

    配れなくても、変化は保存済みで、画面はつなぎ直したときに一覧の API で取り直す。
    """
    _group_send(room_group_name(room_id), {"type": MESSAGE_UPDATED_EVENT_TYPE, "message": message})


def close_user_connections(user_id: int, room_id: int | None = None) -> None:
    """利用者の開いている WebSocket を閉じる。room_id を渡すと、そのルームの接続だけを閉じる。"""
    _group_send(user_group_name(user_id), {"type": CLOSE_EVENT_TYPE, "room_id": room_id})
