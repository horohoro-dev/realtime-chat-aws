import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest
from asgiref.sync import async_to_sync, sync_to_async
from channels.layers import get_channel_layer
from channels.testing import HttpCommunicator, WebsocketCommunicator
from django.conf import settings
from django.test import Client

from apps.rooms import attachments, consumers, realtime
from apps.rooms.models import (
    Attachment,
    AttachmentDisplayStatus,
    AttachmentKind,
    AttachmentStatus,
    Membership,
    Message,
    Room,
)
from config.asgi import application

ALLOWED_ORIGIN = "https://app.example.test"

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def channel_layer(settings):
    """テストごとに新しいメモリの channel layer を使う。"""
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}


@pytest.fixture
def alice(django_user_model):
    return django_user_model.objects.create_user(
        username="alice", password="pass-1234", display_name="Alice"
    )


@pytest.fixture
def bob(django_user_model):
    return django_user_model.objects.create_user(
        username="bob", password="pass-1234", display_name="Bob"
    )


def make_room(name, creator, members=()):
    room = Room.objects.create(name=name, created_by=creator)
    for user in (creator, *members):
        Membership.objects.create(room=room, user=user)
    return room


def logged_in_client(user) -> Client:
    client = Client()
    client.force_login(user)
    return client


def session_cookie(client: Client) -> str:
    return f"{settings.SESSION_COOKIE_NAME}={client.cookies[settings.SESSION_COOKIE_NAME].value}"


def headers(client: Client | None = None, origin: str | None = ALLOWED_ORIGIN):
    result = []
    if origin is not None:
        result.append((b"origin", origin.encode()))
    if client is not None:
        result.append((b"cookie", session_cookie(client).encode()))
    return result


@asynccontextmanager
async def websocket(path: str, header_list) -> AsyncIterator[tuple[WebsocketCommunicator, bool]]:
    communicator = WebsocketCommunicator(application, path, headers=header_list)
    connected, _ = await communicator.connect()
    try:
        yield communicator, connected
    finally:
        await communicator.disconnect()


def connects(path: str, header_list) -> bool:
    async def run() -> bool:
        async with websocket(path, header_list) as (_, connected):
            return connected

    return async_to_sync(run)()


def test_member_can_connect(alice):
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id}/", headers(logged_in_client(alice))) is True


def test_logs_connect_and_disconnect(alice, caplog):
    room = make_room("general", alice)
    client = logged_in_client(alice)

    with caplog.at_level(logging.INFO, logger="apps.rooms.consumers"):
        connects(f"/ws/rooms/{room.id}/", headers(client))

    messages = [record.getMessage() for record in caplog.records]
    assert any(f"user_id={alice.id} room_id={room.id}" in m and "接続" in m for m in messages)
    assert any(f"user_id={alice.id} room_id={room.id}" in m and "切断" in m for m in messages)
    assert not any(client.cookies[settings.SESSION_COOKIE_NAME].value in m for m in messages)


def test_rejects_anonymous(alice):
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id}/", headers()) is False


def test_rejects_non_member(alice, bob):
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id}/", headers(logged_in_client(bob))) is False


def test_rejects_missing_room(alice):
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id + 1}/", headers(logged_in_client(alice))) is False


@pytest.mark.parametrize("path", ["/ws/rooms/abc/", "/ws/unknown/", "/api/health/"])
def test_rejects_unknown_path(alice, path):
    assert connects(path, headers(logged_in_client(alice))) is False


def test_rejects_user_without_display_name(alice, bob):
    room = make_room("general", alice, members=[bob])
    bob.display_name = ""
    bob.save()

    assert connects(f"/ws/rooms/{room.id}/", headers(logged_in_client(bob))) is False


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example.test", "http://app.example.test", "https://app.example.test:8443"],
)
def test_rejects_other_origin(alice, origin):
    room = make_room("general", alice)

    path = f"/ws/rooms/{room.id}/"
    assert connects(path, headers(logged_in_client(alice), origin=origin)) is False


def test_rejects_missing_origin(alice):
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id}/", headers(logged_in_client(alice), origin=None)) is False


def test_rejects_when_channel_layer_is_disabled(alice, settings):
    settings.CHANNEL_LAYERS = {}
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id}/", headers(logged_in_client(alice))) is False


def test_ping_returns_pong(alice):
    room = make_room("general", alice)
    client = logged_in_client(alice)

    async def run():
        async with websocket(f"/ws/rooms/{room.id}/", headers(client)) as (ws, connected):
            assert connected
            await ws.send_to(text_data="not json")
            await ws.send_to(text_data=json.dumps({"type": "other"}))
            await ws.send_to(bytes_data=b"binary")
            assert await ws.receive_nothing()
            await ws.send_json_to({"type": "ping"})
            return await ws.receive_json_from()

    assert async_to_sync(run)() == {"type": "pong"}


def test_posted_message_is_delivered_only_to_same_room(alice, bob):
    room = make_room("general", alice, members=[bob])
    other = make_room("other", alice)
    alice_client = logged_in_client(alice)
    bob_client = logged_in_client(bob)

    async def run():
        async with (
            websocket(f"/ws/rooms/{room.id}/", headers(bob_client)) as (same, same_connected),
            websocket(f"/ws/rooms/{other.id}/", headers(alice_client)) as (diff, diff_connected),
        ):
            assert same_connected
            assert diff_connected
            response = await sync_to_async(alice_client.post)(
                f"/api/rooms/{room.id}/messages/", {"body": "こんにちは"}, "application/json"
            )
            assert response.status_code == 201
            listed = await sync_to_async(bob_client.get)(f"/api/rooms/{room.id}/messages/")
            received = await same.receive_json_from()
            assert await diff.receive_nothing()
            return received, listed.json()

    received, listed = async_to_sync(run)()

    assert received == {"type": "message", "message": listed[-1]}
    assert received["message"]["body"] == "こんにちは"
    assert received["message"]["sender"] == {
        "id": alice.id,
        "public_id": "alice",
        "display_name": "Alice",
        "avatar_url": None,
    }


def test_updated_message_is_delivered_as_message_updated(alice):
    room = make_room("general", alice)
    client = logged_in_client(alice)
    message = {"id": 1, "sender": {"id": alice.id}, "body": "こんにちは", "attachments": []}

    async def run():
        async with websocket(f"/ws/rooms/{room.id}/", headers(client)) as (ws, connected):
            assert connected
            await sync_to_async(realtime.broadcast_message_updated)(room.id, message, [])
            return await ws.receive_json_from()

    assert async_to_sync(run)() == {"type": "message.updated", "message": message}


def attachment_entry(attachment_id, status="ready"):
    return {"id": attachment_id, "status": status}


@pytest.mark.parametrize(
    "broadcast",
    [
        pytest.param(realtime.broadcast_message, id="送信"),
        pytest.param(realtime.broadcast_message_updated, id="message.updated"),
    ],
)
def test_others_receive_only_visible_attachments(alice, bob, broadcast):
    room = make_room("general", alice, members=[bob])
    alice_client = logged_in_client(alice)
    bob_client = logged_in_client(bob)
    with_body = {
        "id": 1,
        "sender": {"id": alice.id},
        "body": "見て",
        "attachments": [attachment_entry("a"), attachment_entry("b", "failed")],
    }
    without_body = {
        "id": 2,
        "sender": {"id": alice.id},
        "body": "",
        "attachments": [attachment_entry("c", "processing")],
    }

    async def run():
        async with (
            websocket(f"/ws/rooms/{room.id}/", headers(alice_client)) as (mine, mine_ok),
            websocket(f"/ws/rooms/{room.id}/", headers(bob_client)) as (others, others_ok),
        ):
            assert mine_ok
            assert others_ok
            await sync_to_async(broadcast)(room.id, with_body, ["a"])
            await sync_to_async(broadcast)(room.id, without_body, [])
            own = [await mine.receive_json_from(), await mine.receive_json_from()]
            received = await others.receive_json_from()
            return own, received, await others.receive_nothing()

    own, received, nothing_more = async_to_sync(run)()

    assert [m["message"] for m in own] == [with_body, without_body]
    assert received["message"] == {**with_body, "attachments": [attachment_entry("a")]}
    assert nothing_more is True


@pytest.fixture
def attachment_settings(settings, monkeypatch):
    settings.ATTACHMENTS_BUCKET = "rc-attachments-test"
    settings.ATTACHMENTS_STATE_MACHINE_ARN = (
        "arn:aws:states:ap-northeast-1:123456789012:stateMachine:rc-attachments-test"
    )
    settings.AWS_REGION = "ap-northeast-1"
    settings.INTERNAL_API_TOKEN = "test-internal-token"
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    attachments.s3_client.cache_clear()
    yield
    attachments.s3_client.cache_clear()


@pytest.mark.usefixtures("attachment_settings")
def test_empty_message_reaches_others_when_video_becomes_visible(alice, bob):
    room = make_room("general", alice, members=[bob])
    alice_client = logged_in_client(alice)
    bob_client = logged_in_client(bob)
    message = Message.objects.create(room=room, sender=alice, body="")
    video = Attachment.objects.create(
        message=message,
        kind=AttachmentKind.VIDEO,
        content_type="video/mp4",
        size=1234,
        filename="clip.mov",
        status=AttachmentStatus.PROCESSING,
    )

    def post_result(**fields):
        response = Client().post(
            "/api/internal/attachments/results/",
            {"message_id": message.id, "results": [{"id": str(video.id), **fields}]},
            content_type="application/json",
            headers={"X-Internal-Token": "test-internal-token"},
        )
        assert response.status_code == 204

    async def run():
        async with (
            websocket(f"/ws/rooms/{room.id}/", headers(alice_client)) as (mine, mine_ok),
            websocket(f"/ws/rooms/{room.id}/", headers(bob_client)) as (others, others_ok),
        ):
            assert mine_ok
            assert others_ok
            await sync_to_async(post_result)(status="ready")
            thumbnail_ready = await mine.receive_json_from()
            not_yet = await others.receive_nothing()
            await sync_to_async(post_result)(display_status="ready")
            return (
                thumbnail_ready,
                not_yet,
                await mine.receive_json_from(),
                await others.receive_json_from(),
            )

    thumbnail_ready, not_yet, own, received = async_to_sync(run)()

    assert thumbnail_ready["type"] == "message.updated"
    assert thumbnail_ready["message"]["attachments"][0]["display_status"] == "none"
    assert not_yet is True
    assert received == own
    assert received["type"] == "message.updated"
    [shown] = received["message"]["attachments"]
    assert (shown["id"], shown["status"], shown["display_status"]) == (
        str(video.id),
        "ready",
        AttachmentDisplayStatus.READY,
    )
    assert shown["file_url"] is not None


def test_removing_member_closes_their_connection_to_that_room(alice, bob):
    room = make_room("general", alice, members=[bob])
    other = make_room("other", alice, members=[bob])
    bob_client = logged_in_client(bob)

    async def run():
        async with (
            websocket(f"/ws/rooms/{room.id}/", headers(bob_client)) as (removed, removed_ok),
            websocket(f"/ws/rooms/{other.id}/", headers(bob_client)) as (kept, kept_ok),
        ):
            assert removed_ok
            assert kept_ok
            await sync_to_async(Membership.objects.filter(room=room, user=bob).delete)()
            return await removed.receive_output(), await kept.receive_nothing()

    assert async_to_sync(run)() == ({"type": "websocket.close"}, True)


def test_removal_right_after_membership_check_closes_connection(alice, bob, monkeypatch):
    room = make_room("general", alice, members=[bob])
    bob_client = logged_in_client(bob)
    can_join = consumers._can_join

    async def can_join_then_removed(user, room_id):
        result = await can_join(user, room_id)
        await sync_to_async(Membership.objects.filter(room=room, user=bob).delete)()
        return result

    monkeypatch.setattr(consumers, "_can_join", can_join_then_removed)

    async def run():
        async with websocket(f"/ws/rooms/{room.id}/", headers(bob_client)) as (ws, connected):
            assert connected
            return await ws.receive_output()

    assert async_to_sync(run)() == {"type": "websocket.close"}


def test_rejected_connection_leaves_no_group(alice, bob):
    room = make_room("general", alice)

    assert connects(f"/ws/rooms/{room.id}/", headers(logged_in_client(bob))) is False
    assert not any(get_channel_layer().groups.values())


def test_logout_closes_all_connections_of_the_user(alice, bob):
    room = make_room("general", alice, members=[bob])
    alice_client = logged_in_client(alice)
    bob_client = logged_in_client(bob)

    async def run():
        async with (
            websocket(f"/ws/rooms/{room.id}/", headers(alice_client)) as (mine, mine_ok),
            websocket(f"/ws/rooms/{room.id}/", headers(bob_client)) as (others, others_ok),
        ):
            assert mine_ok
            assert others_ok
            response = await sync_to_async(alice_client.post)("/api/logout/")
            assert response.status_code == 200
            return await mine.receive_output(), await others.receive_nothing()

    assert async_to_sync(run)() == ({"type": "websocket.close"}, True)


def test_connection_closes_after_max_age(alice, settings):
    settings.WEBSOCKET_MAX_AGE_SECONDS = 0.1
    room = make_room("general", alice)
    client = logged_in_client(alice)

    async def run():
        async with websocket(f"/ws/rooms/{room.id}/", headers(client)) as (ws, connected):
            assert connected
            return await ws.receive_output(timeout=2)

    assert async_to_sync(run)() == {"type": "websocket.close"}


def test_post_returns_201_when_broadcast_fails(alice, monkeypatch, caplog):
    room = make_room("general", alice)

    async def broken_group_send(*_args):
        msg = "channel layer is down"
        raise ConnectionError(msg)

    monkeypatch.setattr(get_channel_layer(), "group_send", broken_group_send)

    with caplog.at_level(logging.ERROR, logger="apps.rooms.realtime"):
        response = logged_in_client(alice).post(
            f"/api/rooms/{room.id}/messages/", {"body": "hello"}, "application/json"
        )

    assert response.status_code == 201
    assert any(f"room.{room.id}" in record.getMessage() for record in caplog.records)


def test_post_returns_201_when_channel_layer_is_disabled(alice, settings):
    settings.CHANNEL_LAYERS = {}
    room = make_room("general", alice)

    response = logged_in_client(alice).post(
        f"/api/rooms/{room.id}/messages/", {"body": "hello"}, "application/json"
    )

    assert response.status_code == 201


def test_health_check_through_asgi():
    async def run():
        communicator = HttpCommunicator(application, "GET", "/api/health/")
        return await communicator.get_response()

    response = async_to_sync(run)()

    assert response["status"] == 200
    assert json.loads(response["body"]) == {"status": "ok"}


def test_message_for_viewer_without_visible_ids_shows_no_attachments_to_others():
    message = {"sender": {"id": 1}, "body": "", "attachments": [{"id": "a"}]}
    event = {"type": realtime.MESSAGE_EVENT_TYPE, "message": message}

    assert realtime.message_for_viewer(event, 1) == message
    assert realtime.message_for_viewer(event, 2) is None
    assert realtime.message_for_viewer({**event, "message": {**message, "body": "x"}}, 2) == {
        **message,
        "body": "x",
        "attachments": [],
    }
