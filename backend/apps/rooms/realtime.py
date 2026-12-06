"""ルームの WebSocket への配信。

配信する JSON は {"type": "message", "message": <メッセージ>} の形。
<メッセージ> は、メッセージの一覧の API が返す1件と同じ。
"""

import logging
from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)

MESSAGE_EVENT_TYPE = "chat.message"


def room_group_name(room_id: int) -> str:
    return f"room.{room_id}"


def broadcast_message(room_id: int, message: dict[str, Any]) -> None:
    """ルームにつないでいる WebSocket にメッセージを配る。

    channel layer がなければ何もしない。配れなくても例外は出さず、ログに残す。
    メッセージは保存済みで、画面はつなぎ直したときに一覧の API で取り直す。
    """
    try:
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(
            room_group_name(room_id), {"type": MESSAGE_EVENT_TYPE, "message": message}
        )
    except Exception:
        logger.exception("メッセージを配信できませんでした: room_id=%s", room_id)
