import base64
import json
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from botocore.stub import Stubber

from apps.rooms import attachments, views
from apps.rooms.attachments import MB
from apps.rooms.models import (
    Attachment,
    AttachmentDisplayStatus,
    AttachmentKind,
    AttachmentStatus,
    Membership,
    Message,
    Room,
)

BUCKET = "rc-attachments-test"
REGION = "ap-northeast-1"
STATE_MACHINE_ARN = f"arn:aws:states:{REGION}:123456789012:stateMachine:rc-attachments-test"


@pytest.fixture
def alice(django_user_model):
    return django_user_model.objects.create_user(username="alice", password="pass-1234")


@pytest.fixture
def bob(django_user_model):
    return django_user_model.objects.create_user(username="bob", password="pass-1234")


@pytest.fixture
def carol(django_user_model):
    return django_user_model.objects.create_user(username="carol", password="pass-1234")


@pytest.fixture
def room(alice, bob):
    room = Room.objects.create(name="general", created_by=alice)
    Membership.objects.create(room=room, user=alice)
    Membership.objects.create(room=room, user=bob)
    return room


@pytest.fixture
def aws(settings, monkeypatch):
    """添付の設定を入れ、S3 と Step Functions の呼び出しを Stubber で置き換える。"""
    settings.ATTACHMENTS_BUCKET = BUCKET
    settings.ATTACHMENTS_STATE_MACHINE_ARN = STATE_MACHINE_ARN
    settings.AWS_REGION = REGION
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    attachments.s3_client.cache_clear()
    attachments.stepfunctions_client.cache_clear()
    with (
        Stubber(attachments.s3_client()) as s3,
        Stubber(attachments.stepfunctions_client()) as sfn,
    ):
        yield SimpleNamespace(s3=s3, sfn=sfn)
        s3.assert_no_pending_responses()
        sfn.assert_no_pending_responses()
    attachments.s3_client.cache_clear()
    attachments.stepfunctions_client.cache_clear()


def new_attachment(content_type="image/png", size=1234, filename="a.png"):
    return {"filename": filename, "content_type": content_type, "size": size}


def send(client, room, new_attachments, body=""):
    return client.post(
        f"/api/rooms/{room.id}/messages/",
        {"body": body, "attachments": new_attachments},
        content_type="application/json",
    )


def complete(client, message, uploaded=(), failed=()):
    return client.post(
        f"/api/rooms/{message.room_id}/messages/{message.id}/attachments/complete/",
        {"uploaded": [str(i) for i in uploaded], "failed": [str(i) for i in failed]},
        content_type="application/json",
    )


def make_attachment(message, **fields):
    defaults = {
        "kind": AttachmentKind.IMAGE,
        "content_type": "image/png",
        "size": 1234,
        "filename": "a.png",
        "status": AttachmentStatus.UPLOADING,
    }
    return Attachment.objects.create(message=message, **{**defaults, **fields})


def set_created_at(attachment, age):
    Attachment.objects.filter(pk=attachment.pk).update(created_at=datetime.now(UTC) - age)


def original(room, attachment):
    return f"attachments/{room.id}/{attachment.id}"


def url_key(url):
    return urlparse(url).path.lstrip("/")


def statuses(*items):
    return [Attachment.objects.get(pk=item.pk).status for item in items]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "new_attachments",
    [
        pytest.param([new_attachment(content_type="image/svg+xml")], id="種類"),
        pytest.param([new_attachment(size=10 * MB + 1)], id="画像の大きさ"),
        pytest.param([new_attachment("video/mp4", 100 * MB + 1, "a.mp4")], id="動画の大きさ"),
        pytest.param([new_attachment("application/pdf", 20 * MB + 1, "a.pdf")], id="PDFの大きさ"),
        pytest.param([new_attachment(size=0)], id="空のファイル"),
        pytest.param([new_attachment(filename="a" * 256)], id="ファイル名の長さ"),
        pytest.param([new_attachment() for _ in range(5)], id="数"),
    ],
)
def test_send_rejects_attachments_out_of_rules(client, alice, room, aws, new_attachments):
    client.force_login(alice)

    response = send(client, room, new_attachments)

    assert response.status_code == 400
    assert "attachments" in response.json()
    assert not Message.objects.exists()
    assert not Attachment.objects.exists()


@pytest.mark.django_db
def test_send_accepts_attachments_at_limits(client, alice, room, aws):
    client.force_login(alice)

    response = send(
        client,
        room,
        [
            new_attachment("image/webp", 10 * MB, "a" * 251 + ".png"),
            new_attachment("video/quicktime", 100 * MB, "b.mov"),
            new_attachment("application/pdf", 20 * MB, "c.pdf"),
            new_attachment("image/gif", 1, "d.gif"),
        ],
    )

    assert response.status_code == 201
    assert [a["kind"] for a in response.json()["attachments"]] == ["image", "video", "pdf", "image"]


@pytest.mark.django_db
def test_send_rejects_message_without_body_and_attachments(client, alice, room, aws):
    client.force_login(alice)

    response = send(client, room, [], body="  ")

    assert response.status_code == 400
    assert response.json() == {"body": ["この項目は空にできません。"]}


@pytest.mark.django_db
def test_send_creates_uploading_attachments_with_presigned_post(client, alice, room, aws):
    client.force_login(alice)
    sent_at = datetime.now(UTC)

    response = send(
        client,
        room,
        [
            new_attachment("image/png", 2048, "写真.png"),
            new_attachment("application/pdf", 10, "a.pdf"),
        ],
    )

    assert response.status_code == 201
    body = response.json()
    assert body["body"] == ""
    image, pdf = Attachment.objects.order_by("created_at")
    assert (image.kind, image.status, image.display_status) == ("image", "uploading", "none")
    assert (image.content_type, image.size, image.filename) == ("image/png", 2048, "写真.png")
    assert pdf.kind == "pdf"
    assert image.message_id == pdf.message_id == body["id"]

    first = body["attachments"][0]
    assert first["id"] == str(image.id)
    assert first["status"] == "uploading"
    assert first["thumbnail_url"] is None
    assert first["display_url"] is None
    assert first["file_url"] is None
    upload = first["upload"]
    assert upload["url"] == f"https://{BUCKET}.s3.{REGION}.amazonaws.com/"
    assert upload["fields"]["key"] == original(room, image)
    assert upload["fields"]["Content-Type"] == "image/png"
    policy = json.loads(base64.b64decode(upload["fields"]["policy"]))
    assert {"Content-Type": "image/png"} in policy["conditions"]
    assert ["content-length-range", 1, 10 * MB] in policy["conditions"]
    assert {"key": original(room, image)} in policy["conditions"]
    expiration = datetime.fromisoformat(policy["expiration"])
    assert timedelta(minutes=14) < expiration - sent_at <= timedelta(minutes=15, seconds=5)

    pdf_policy = json.loads(base64.b64decode(body["attachments"][1]["upload"]["fields"]["policy"]))
    assert ["content-length-range", 1, 20 * MB] in pdf_policy["conditions"]


@pytest.mark.django_db
def test_send_broadcasts_message_without_upload(
    client, alice, room, aws, monkeypatch, django_capture_on_commit_callbacks
):
    delivered = []
    monkeypatch.setattr(views, "broadcast_message", lambda *args: delivered.append(args))
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True):
        response = send(client, room, [new_attachment()])

    assert response.status_code == 201
    listed = client.get(f"/api/rooms/{room.id}/messages/").json()
    assert delivered == [(room.id, listed[-1])]
    assert "upload" not in delivered[0][1]["attachments"][0]


@pytest.mark.django_db
def test_complete_checks_uploads_and_starts_execution_once(
    client, alice, room, aws, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    ok = make_attachment(message)
    wrong_size = make_attachment(message, kind="video", content_type="video/mp4", size=5000)
    missing = make_attachment(message, kind="pdf", content_type="application/pdf")
    upload_failed = make_attachment(message)
    aws.s3.add_response(
        "head_object",
        {"ContentLength": 1234, "ContentType": "image/png"},
        {"Bucket": BUCKET, "Key": original(room, ok)},
    )
    aws.s3.add_response(
        "head_object",
        {"ContentLength": 4999, "ContentType": "video/mp4"},
        {"Bucket": BUCKET, "Key": original(room, wrong_size)},
    )
    aws.s3.add_client_error(
        "head_object",
        service_error_code="404",
        http_status_code=404,
        expected_params={"Bucket": BUCKET, "Key": original(room, missing)},
    )
    execution_input = {
        "message_id": message.id,
        "attachments": [{"id": str(ok.id), "kind": "image", "key": original(room, ok)}],
    }
    aws.sfn.add_response(
        "start_execution",
        {"executionArn": f"{STATE_MACHINE_ARN}:{message.id}", "startDate": datetime.now(UTC)},
        {
            "stateMachineArn": STATE_MACHINE_ARN,
            "name": str(message.id),
            "input": json.dumps(execution_input),
        },
    )
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(
            client, message, uploaded=[ok.id, wrong_size.id, missing.id], failed=[upload_failed.id]
        )

    assert response.status_code == 200
    assert len(callbacks) == 1
    assert [a["status"] for a in response.json()["attachments"]] == [
        "processing",
        "failed",
        "failed",
        "failed",
    ]
    assert statuses(ok, wrong_size, missing, upload_failed) == [
        "processing",
        "failed",
        "failed",
        "failed",
    ]

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        again = complete(client, message, uploaded=[ok.id, wrong_size.id, missing.id])

    assert again.status_code == 200
    assert callbacks == []
    assert statuses(ok, wrong_size, missing, upload_failed) == [
        "processing",
        "failed",
        "failed",
        "failed",
    ]


@pytest.mark.django_db
def test_complete_split_across_calls_starts_one_execution_with_all_attachments(
    client, alice, room, aws, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    first = make_attachment(message)
    second = make_attachment(message)
    aws.s3.add_response("head_object", {"ContentLength": 1234, "ContentType": "image/png"})
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(client, message, uploaded=[first.id])

    assert response.status_code == 200
    assert callbacks == []
    assert statuses(first, second) == ["processing", "uploading"]

    aws.s3.add_response("head_object", {"ContentLength": 1234, "ContentType": "image/png"})
    execution_input = {
        "message_id": message.id,
        "attachments": [
            {"id": str(a.id), "kind": "image", "key": original(room, a)} for a in (first, second)
        ],
    }
    aws.sfn.add_response(
        "start_execution",
        {"executionArn": f"{STATE_MACHINE_ARN}:{message.id}", "startDate": datetime.now(UTC)},
        {
            "stateMachineArn": STATE_MACHINE_ARN,
            "name": str(message.id),
            "input": json.dumps(execution_input),
        },
    )

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(client, message, uploaded=[second.id])

    assert response.status_code == 200
    assert len(callbacks) == 1
    assert statuses(first, second) == ["processing", "processing"]


@pytest.mark.django_db
def test_complete_without_uploaded_attachments_does_not_start_execution(
    client, alice, room, aws, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message)
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(client, message, failed=[attachment.id])

    assert response.status_code == 200
    assert callbacks == []
    assert statuses(attachment) == ["failed"]


@pytest.mark.django_db
def test_complete_marks_failed_when_execution_cannot_start(
    client, alice, room, aws, django_capture_on_commit_callbacks, caplog
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message)
    aws.s3.add_response("head_object", {"ContentLength": 1234, "ContentType": "image/png"})
    aws.sfn.add_client_error("start_execution", service_error_code="ExecutionAlreadyExists")
    client.force_login(alice)

    with (
        caplog.at_level(logging.ERROR, logger="apps.rooms.attachments"),
        django_capture_on_commit_callbacks(execute=True),
    ):
        response = complete(client, message, uploaded=[attachment.id])

    assert response.status_code == 200
    assert statuses(attachment) == ["failed"]
    assert any(f"message_id={message.id}" in r.getMessage() for r in caplog.records)


@pytest.mark.django_db
def test_complete_ignores_uploading_older_than_an_hour(client, alice, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message)
    set_created_at(attachment, timedelta(hours=1, minutes=1))
    client.force_login(alice)

    response = complete(client, message, uploaded=[attachment.id])

    assert response.status_code == 200
    assert statuses(attachment) == ["uploading"]
    assert response.json()["attachments"][0]["status"] == "failed"


@pytest.mark.django_db
def test_complete_rejects_other_than_sender(client, alice, bob, carol, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message)

    client.force_login(bob)
    assert complete(client, message, uploaded=[attachment.id]).status_code == 403

    client.force_login(carol)
    assert complete(client, message, uploaded=[attachment.id]).status_code == 404

    assert statuses(attachment) == ["uploading"]


@pytest.mark.django_db
def test_list_display_url_follows_display_status(client, alice, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    image = make_attachment(
        message,
        status=AttachmentStatus.READY,
        display_status=AttachmentDisplayStatus.READY,
        filename="写真 1.png",
    )
    video = make_attachment(
        message, kind="video", content_type="video/mp4", status=AttachmentStatus.READY
    )
    video_failed = make_attachment(
        message,
        kind="video",
        content_type="video/mp4",
        status=AttachmentStatus.READY,
        display_status=AttachmentDisplayStatus.FAILED,
    )
    pdf = make_attachment(
        message, kind="pdf", content_type="application/pdf", status=AttachmentStatus.READY
    )
    processing = make_attachment(message, status=AttachmentStatus.PROCESSING)
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/messages/")

    assert response.status_code == 200
    listed = {a["id"]: a for a in response.json()[0]["attachments"]}
    assert url_key(listed[str(image.id)]["display_url"]) == f"display/{room.id}/{image.id}.webp"
    assert url_key(listed[str(video.id)]["display_url"]) == original(room, video)
    assert url_key(listed[str(video_failed.id)]["display_url"]) == original(room, video_failed)
    assert listed[str(pdf.id)]["display_url"] is None

    for item in (image, video, video_failed, pdf):
        entry = listed[str(item.id)]
        assert url_key(entry["thumbnail_url"]) == f"thumbnails/{room.id}/{item.id}.webp"
        file_url = urlparse(entry["file_url"])
        assert file_url.path.lstrip("/") == original(room, item)
        query = parse_qs(file_url.query)
        assert query["response-content-disposition"][0].startswith("attachment;")
        assert query["X-Amz-Expires"] == ["3600"]
        assert urlparse(entry["thumbnail_url"]).hostname == f"{BUCKET}.s3.{REGION}.amazonaws.com"

    image_disposition = parse_qs(urlparse(listed[str(image.id)]["file_url"]).query)
    assert image_disposition["response-content-disposition"] == [
        "attachment; filename*=UTF-8''%E5%86%99%E7%9C%9F%201.png"
    ]
    display_query = parse_qs(urlparse(listed[str(image.id)]["display_url"]).query)
    assert "response-content-disposition" not in display_query

    assert listed[str(processing.id)] == {
        "id": str(processing.id),
        "kind": "image",
        "filename": "a.png",
        "size": 1234,
        "status": "processing",
        "display_status": "none",
        "thumbnail_url": None,
        "display_url": None,
        "file_url": None,
    }


@pytest.mark.django_db
def test_list_returns_expired_and_stale_uploading_as_failed(client, alice, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    expired = make_attachment(
        message, status=AttachmentStatus.READY, display_status=AttachmentDisplayStatus.READY
    )
    set_created_at(expired, timedelta(days=90, minutes=1))
    stale = make_attachment(message)
    set_created_at(stale, timedelta(hours=1, minutes=1))
    uploading = make_attachment(message)
    set_created_at(uploading, timedelta(minutes=59))
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/messages/")

    listed = {a["id"]: a for a in response.json()[0]["attachments"]}
    assert listed[str(expired.id)]["status"] == "expired"
    assert listed[str(expired.id)]["thumbnail_url"] is None
    assert listed[str(expired.id)]["display_url"] is None
    assert listed[str(expired.id)]["file_url"] is None
    assert listed[str(stale.id)]["status"] == "failed"
    assert listed[str(uploading.id)]["status"] == "uploading"
    assert statuses(expired, stale) == ["ready", "uploading"]


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("bucket", "state_machine_arn"), [("", ""), (BUCKET, ""), ("", STATE_MACHINE_ARN)]
)
def test_without_settings_attachments_are_rejected_and_plain_messages_work(
    client, alice, room, settings, bucket, state_machine_arn
):
    settings.ATTACHMENTS_BUCKET = bucket
    settings.ATTACHMENTS_STATE_MACHINE_ARN = state_machine_arn
    client.force_login(alice)

    assert client.get("/api/me/").json()["attachments_enabled"] is False

    response = send(client, room, [new_attachment()], body="hello")
    assert response.status_code == 400
    assert response.json() == {"attachments": ["この環境では添付ファイルを使えません。"]}
    assert not Message.objects.exists()

    response = send(client, room, [], body="hello")
    assert response.status_code == 201
    assert response.json()["attachments"] == []

    response = client.post(
        f"/api/rooms/{room.id}/messages/", {"body": "hi"}, content_type="application/json"
    )
    assert response.status_code == 201

    message = Message.objects.first()
    assert complete(client, message).status_code == 400


@pytest.mark.django_db
def test_me_reports_attachments_enabled_with_settings(client, alice, aws):
    client.force_login(alice)

    assert client.get("/api/me/").json()["attachments_enabled"] is True
