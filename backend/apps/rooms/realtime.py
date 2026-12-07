"""ルームの WebSocket への配信と、開いている接続を閉じる知らせ。

配信する JSON は次の形。<メッセージ> は、メッセージの一覧の API が返す1件と同じ。
- 新しいメッセージ：{"type": "message", "message": <メッセージ>}
- 添付の状態が変わったメッセージ：{"type": "message.updated", "message": <メッセージ>}

channel layer には、送った本人に返す形（すべての添付）と、出せる添付（出せる添付だった expired を
含む）の id を流す。接続ごとに message_for_viewer で、つないでいる人に返す形に絞ってから送る。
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


def _message_event(
    event_type: str, message: dict[str, Any], visible_attachment_ids: list[str]
) -> dict[str, Any]:
    return {
        "type": event_type,
        "message": message,
        "visible_attachment_ids": visible_attachment_ids,
    }


def message_for_viewer(event: dict[str, Any], viewer_id: int) -> dict[str, Any] | None:
    """配るメッセージを、見る人に返す形にする。返すものがなければ None。

    送った本人には、すべての添付を返す。ほかの人には、出せる添付だけを返し、
    本文が空でそれが1つもなければ返さない。
    """
    message = event["message"]
    if message["sender"]["id"] == viewer_id:
        return message
    # 入れ替えの途中で古いタスクが流したイベントには、このキーがない
    visible = set(event.get("visible_attachment_ids", []))
    shown = [a for a in message["attachments"] if a["id"] in visible]
    if not message["body"] and not shown:
        return None
    return {**message, "attachments": shown}


def broadcast_message(
    room_id: int, message: dict[str, Any], visible_attachment_ids: list[str]
) -> None:
    """ルームにつないでいる WebSocket にメッセージを配る。

    配れなくても、メッセージは保存済みで、画面はつなぎ直したときに一覧の API で取り直す。
    """
    _group_send(
        room_group_name(room_id),
        _message_event(MESSAGE_EVENT_TYPE, message, visible_attachment_ids),
    )


def broadcast_message_updated(
    room_id: int, message: dict[str, Any], visible_attachment_ids: list[str]
) -> None:
    """ルームにつないでいる WebSocket に、添付の状態が変わったメッセージを配る。

    配れなくても、変化は保存済みで、画面はつなぎ直したときに一覧の API で取り直す。
    """
    _group_send(
        room_group_name(room_id),
        _message_event(MESSAGE_UPDATED_EVENT_TYPE, message, visible_attachment_ids),
    )


def close_user_connections(user_id: int, room_id: int | None = None) -> None:
    """利用者の開いている WebSocket を閉じる。room_id を渡すと、そのルームの接続だけを閉じる。"""
    _group_send(user_group_name(user_id), {"type": CLOSE_EVENT_TYPE, "room_id": room_id})
