import base64
import json
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from botocore.stub import Stubber
from django.test import Client

from apps.rooms import attachments, views
from apps.rooms.attachments import MB
from apps.rooms.models import (
    Attachment,
    AttachmentDisplayStatus,
    AttachmentKind,
    AttachmentScanStatus,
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
    return django_user_model.objects.create_user(
        username="alice", password="pass-1234", display_name="Alice"
    )


@pytest.fixture
def bob(django_user_model):
    return django_user_model.objects.create_user(
        username="bob", password="pass-1234", display_name="Bob"
    )


@pytest.fixture
def carol(django_user_model):
    return django_user_model.objects.create_user(
        username="carol", password="pass-1234", display_name="Carol"
    )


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


class Delivered(list):
    """配ったもの。（ルームの id, メッセージ）を並べ、出せる添付の id を visible に並べる。"""

    def __init__(self):
        super().__init__()
        self.visible = []

    def record(self, room_id, message, visible_attachment_ids):
        self.append((room_id, message))
        self.visible.append(visible_attachment_ids)


@pytest.fixture
def updates(monkeypatch):
    """message.updated として配ったもの。"""
    delivered = Delivered()
    monkeypatch.setattr(views, "broadcast_message_updated", delivered.record)
    return delivered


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


URL_FIELDS = ("thumbnail_url", "display_url", "file_url")


def without_signatures(message):
    """署名付き URL は作った秒が署名に入るので、比べるときはクエリを除く。"""
    attachments = [
        {
            key: urlparse(value)._replace(query="").geturl()
            if key in URL_FIELDS and value
            else value
            for key, value in attachment.items()
        }
        for attachment in message["attachments"]
    ]
    return {**message, "attachments": attachments}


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
    delivered = Delivered()
    monkeypatch.setattr(views, "broadcast_message", delivered.record)
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True):
        response = send(client, room, [new_attachment()])

    assert response.status_code == 201
    listed = client.get(f"/api/rooms/{room.id}/messages/").json()
    assert delivered == [(room.id, listed[-1])]
    assert delivered.visible == [[]]
    assert "upload" not in delivered[0][1]["attachments"][0]


def execution_input(attachment, scan_status="NO_THREATS_FOUND"):
    message = attachment.message
    return {
        "message_id": message.id,
        "attachment": {
            "id": str(attachment.id),
            "kind": attachment.kind,
            "key": original(message.room, attachment),
        },
        "scan_status": scan_status,
    }


def expect_execution(aws, attachment, scan_status="NO_THREATS_FOUND"):
    """添付の実行が1回始まることを Stubber に待たせる。待たせていない実行は、テストを失敗させる。"""
    aws.sfn.add_response(
        "start_execution",
        {"executionArn": f"{STATE_MACHINE_ARN}:{attachment.id}", "startDate": datetime.now(UTC)},
        {
            "stateMachineArn": STATE_MACHINE_ARN,
            "name": str(attachment.id),
            "input": json.dumps(execution_input(attachment, scan_status)),
        },
    )


def expect_uploaded(aws, attachment, size=1234):
    key = original(attachment.message.room, attachment)
    aws.s3.add_response(
        "list_objects_v2",
        {"Contents": [{"Key": key, "Size": size}]},
        {"Bucket": BUCKET, "Prefix": key, "MaxKeys": 1},
    )


def scan_statuses(*items):
    return [Attachment.objects.get(pk=item.pk).scan_status for item in items]


@pytest.mark.django_db
def test_complete_checks_uploads_and_starts_execution_only_for_scanned(
    client, alice, room, aws, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    ok = make_attachment(message, scan_status=AttachmentScanStatus.NO_THREATS_FOUND)
    not_scanned = make_attachment(message)
    wrong_size = make_attachment(message, kind="video", content_type="video/mp4", size=5000)
    missing = make_attachment(message, kind="pdf", content_type="application/pdf")
    upload_failed = make_attachment(message)
    for attachment, contents in (
        (ok, [{"Key": original(room, ok), "Size": 1234}]),
        (not_scanned, [{"Key": original(room, not_scanned), "Size": 1234}]),
        (wrong_size, [{"Key": original(room, wrong_size), "Size": 4999}]),
        (missing, []),
    ):
        aws.s3.add_response(
            "list_objects_v2",
            {"Contents": contents},
            {"Bucket": BUCKET, "Prefix": original(room, attachment), "MaxKeys": 1},
        )
    expect_execution(aws, ok)
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(
            client,
            message,
            uploaded=[ok.id, not_scanned.id, wrong_size.id, missing.id],
            failed=[upload_failed.id],
        )

    assert response.status_code == 200
    assert len(callbacks) == 2
    assert updates == [(room.id, response.json())]
    assert [a["status"] for a in response.json()["attachments"]] == [
        "processing",
        "processing",
        "failed",
        "failed",
        "failed",
    ]
    assert statuses(ok, not_scanned, wrong_size, missing, upload_failed) == [
        "processing",
        "processing",
        "failed",
        "failed",
        "failed",
    ]

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        again = complete(client, message, uploaded=[ok.id, wrong_size.id, missing.id])

    assert again.status_code == 200
    assert callbacks == []
    assert len(updates) == 1


@pytest.mark.django_db
def test_complete_split_across_calls_starts_execution_per_attachment(
    client, alice, room, aws, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    first = make_attachment(message, scan_status=AttachmentScanStatus.NO_THREATS_FOUND)
    second = make_attachment(message, scan_status=AttachmentScanStatus.NO_THREATS_FOUND)
    client.force_login(alice)

    expect_uploaded(aws, first)
    expect_execution(aws, first)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(client, message, uploaded=[first.id])

    assert response.status_code == 200
    assert len(callbacks) == 2
    assert updates == [(room.id, response.json())]
    assert statuses(first, second) == ["processing", "uploading"]

    expect_uploaded(aws, second)
    expect_execution(aws, second)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(client, message, uploaded=[second.id])

    assert response.status_code == 200
    assert len(callbacks) == 2
    assert updates[-1] == (room.id, response.json())
    assert statuses(first, second) == ["processing", "processing"]


@pytest.mark.django_db
def test_complete_without_uploaded_attachments_does_not_start_execution(
    client, alice, room, aws, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, scan_status=AttachmentScanStatus.NO_THREATS_FOUND)
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = complete(client, message, failed=[attachment.id])

    assert response.status_code == 200
    assert len(callbacks) == 1
    assert updates == [(room.id, response.json())]
    assert statuses(attachment) == ["failed"]


@pytest.mark.django_db
def test_complete_marks_failed_when_execution_cannot_start(
    client, room, aws, updates, django_capture_on_commit_callbacks, caplog
):
    alice = room.created_by
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, scan_status=AttachmentScanStatus.NO_THREATS_FOUND)
    expect_uploaded(aws, attachment)
    aws.sfn.add_client_error("start_execution", service_error_code="ExecutionAlreadyExists")
    client.force_login(alice)

    with (
        caplog.at_level(logging.ERROR, logger="apps.rooms.attachments"),
        django_capture_on_commit_callbacks(execute=True),
    ):
        response = complete(client, message, uploaded=[attachment.id])

    assert response.status_code == 200
    assert statuses(attachment) == ["failed"]
    listed = client.get(f"/api/rooms/{room.id}/messages/").json()
    assert updates == [(room.id, listed[-1])]
    assert updates[0][1]["attachments"][0]["status"] == "failed"
    assert any(f"id={attachment.id}" in r.getMessage() for r in caplog.records)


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


def ready(message, **fields):
    return make_attachment(
        message,
        status=AttachmentStatus.READY,
        display_status=AttachmentDisplayStatus.READY,
        **fields,
    )


def disposition(url):
    return parse_qs(urlparse(url).query).get("response-content-disposition")


@pytest.mark.django_db
def test_list_urls_point_to_display_files_and_never_to_originals(client, alice, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    image = ready(message, filename="写真 1.png")
    video = ready(message, kind="video", content_type="video/mp4", filename="clip.mov")
    pdf = ready(message, kind="pdf", content_type="application/pdf", filename="資料.pdf")
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/messages/")

    assert response.status_code == 200
    listed = {a["id"]: a for a in response.json()[0]["attachments"]}
    image_entry, video_entry, pdf_entry = (listed[str(a.id)] for a in (image, video, pdf))
    assert url_key(image_entry["display_url"]) == f"display/{room.id}/{image.id}.webp"
    assert url_key(image_entry["file_url"]) == f"display/{room.id}/{image.id}.webp"
    assert url_key(video_entry["display_url"]) == f"display/{room.id}/{video.id}.mp4"
    assert url_key(video_entry["file_url"]) == f"display/{room.id}/{video.id}.mp4"
    assert pdf_entry["display_url"] is None
    assert url_key(pdf_entry["file_url"]) == f"display/{room.id}/{pdf.id}.pdf"

    for item, entry in ((image, image_entry), (video, video_entry), (pdf, pdf_entry)):
        assert url_key(entry["thumbnail_url"]) == f"thumbnails/{room.id}/{item.id}.webp"
        for name in ("thumbnail_url", "display_url", "file_url"):
            if entry[name] is not None:
                assert not url_key(entry[name]).startswith("attachments/")
        query = parse_qs(urlparse(entry["file_url"]).query)
        assert query["X-Amz-Expires"] == ["3600"]
        assert urlparse(entry["thumbnail_url"]).hostname == f"{BUCKET}.s3.{REGION}.amazonaws.com"

    assert disposition(image_entry["file_url"]) == [
        "attachment; filename*=UTF-8''%E5%86%99%E7%9C%9F%201.webp"
    ]
    assert disposition(video_entry["file_url"]) == ["attachment; filename*=UTF-8''clip.mp4"]
    assert disposition(pdf_entry["file_url"]) == [
        "attachment; filename*=UTF-8''%E8%B3%87%E6%96%99.pdf"
    ]
    assert disposition(image_entry["display_url"]) is None
    assert disposition(video_entry["display_url"]) is None


@pytest.mark.django_db
def test_list_gives_no_urls_to_attachments_that_cannot_be_shown(client, alice, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    video_compressing = make_attachment(
        message, kind="video", content_type="video/mp4", status=AttachmentStatus.READY
    )
    video_failed = make_attachment(
        message,
        kind="video",
        content_type="video/mp4",
        status=AttachmentStatus.READY,
        display_status=AttachmentDisplayStatus.FAILED,
    )
    processing = make_attachment(message, status=AttachmentStatus.PROCESSING)
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/messages/")

    listed = {a["id"]: a for a in response.json()[0]["attachments"]}
    for item in (video_compressing, video_failed, processing):
        entry = listed[str(item.id)]
        assert (entry["thumbnail_url"], entry["display_url"], entry["file_url"]) == (
            None,
            None,
            None,
        )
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


@pytest.mark.parametrize(
    ("kind", "filename", "expected"),
    [
        pytest.param("image", "写真.png", "写真.webp", id="画像"),
        pytest.param("image", "a.b.jpeg", "a.b.webp", id="点が2つ"),
        pytest.param("image", "noext", "noext.webp", id="拡張子なし"),
        pytest.param("image", ".png", ".png.webp", id="点で始まる"),
        pytest.param("video", "clip.MOV", "clip.mp4", id="動画"),
        pytest.param("video", "clip.mp4", "clip.mp4", id="動画のmp4"),
        pytest.param("pdf", "資料.v2.pdf", "資料.v2.pdf", id="PDFはそのまま"),
    ],
)
def test_download_filename_replaces_extension_for_images_and_videos(kind, filename, expected):
    attachment = Attachment(kind=kind, filename=filename)

    assert attachments.download_filename(attachment) == expected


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


@pytest.mark.django_db
def test_list_returns_processing_past_upload_and_processing_timeouts_as_failed(
    client, alice, room, aws
):
    # 送信から1時間かけてアップロードし、processing になってから
    # 1時間を過ぎた添付だけを failed にする
    message = Message.objects.create(room=room, sender=alice, body="")
    stale = make_attachment(message, status=AttachmentStatus.PROCESSING)
    set_created_at(stale, timedelta(hours=2, minutes=1))
    processing = make_attachment(message, status=AttachmentStatus.PROCESSING)
    set_created_at(processing, timedelta(hours=1, minutes=59))
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/messages/")

    listed = {a["id"]: a for a in response.json()[0]["attachments"]}
    assert listed[str(stale.id)]["status"] == "failed"
    assert listed[str(stale.id)]["file_url"] is None
    assert listed[str(processing.id)]["status"] == "processing"
    assert statuses(stale, processing) == ["processing", "processing"]


@pytest.mark.django_db
def test_list_returns_all_attachments_to_sender_and_only_visible_ones_to_others(
    client, alice, bob, room, aws
):
    message = Message.objects.create(room=room, sender=alice, body="")
    uploading = make_attachment(message)
    processing = make_attachment(message, status=AttachmentStatus.PROCESSING)
    compressing = make_attachment(
        message, kind="video", content_type="video/mp4", status=AttachmentStatus.READY
    )
    failed = make_attachment(message, status=AttachmentStatus.FAILED)
    infected = make_attachment(message, status=AttachmentStatus.INFECTED)
    display_failed = make_attachment(
        message,
        kind="video",
        content_type="video/mp4",
        status=AttachmentStatus.READY,
        display_status=AttachmentDisplayStatus.FAILED,
    )
    visible = ready(message)
    expired_visible = ready(message)
    set_created_at(expired_visible, timedelta(days=90, minutes=1))
    expired_hidden = make_attachment(message, status=AttachmentStatus.PROCESSING)
    set_created_at(expired_hidden, timedelta(days=90, minutes=1))
    everything = [
        uploading,
        processing,
        compressing,
        failed,
        infected,
        display_failed,
        visible,
        expired_visible,
        expired_hidden,
    ]

    client.force_login(alice)
    own = client.get(f"/api/rooms/{room.id}/messages/").json()
    client.force_login(bob)
    others = client.get(f"/api/rooms/{room.id}/messages/").json()

    assert {a["id"] for a in own[0]["attachments"]} == {str(a.id) for a in everything}
    shown = {a["id"]: a for a in others[0]["attachments"]}
    assert {i: a["status"] for i, a in shown.items()} == {
        str(visible.id): "ready",
        str(expired_visible.id): "expired",
    }
    assert url_key(shown[str(visible.id)]["file_url"]) == f"display/{room.id}/{visible.id}.webp"
    assert shown[str(expired_visible.id)]["file_url"] is None


@pytest.mark.django_db
def test_list_keeps_message_with_body_and_drops_its_hidden_attachments_for_others(
    client, alice, bob, room, aws
):
    message = Message.objects.create(room=room, sender=alice, body="見て")
    make_attachment(message, status=AttachmentStatus.FAILED)
    client.force_login(bob)

    listed = client.get(f"/api/rooms/{room.id}/messages/").json()

    assert [(m["id"], m["body"], m["attachments"]) for m in listed] == [(message.id, "見て", [])]


@pytest.mark.django_db
def test_list_leaves_out_empty_messages_without_visible_attachments_without_shortening_page(
    client, alice, bob, room, aws
):
    texts = [
        Message.objects.create(room=room, sender=alice, body=f"m{i}")
        for i in range(views.LATEST_MESSAGE_COUNT)
    ]
    hidden = []
    for status in (AttachmentStatus.PROCESSING, AttachmentStatus.FAILED, AttachmentStatus.READY):
        message = Message.objects.create(room=room, sender=alice, body="")
        make_attachment(message, kind="video", content_type="video/mp4", status=status)
        hidden.append(message)
    shown = Message.objects.create(room=room, sender=alice, body="")
    ready(shown)

    client.force_login(bob)
    others = client.get(f"/api/rooms/{room.id}/messages/").json()
    client.force_login(alice)
    own = client.get(f"/api/rooms/{room.id}/messages/").json()

    assert len(others) == views.LATEST_MESSAGE_COUNT
    assert [m["id"] for m in others] == [m.id for m in [*texts[1:], shown]]
    assert len(own) == views.LATEST_MESSAGE_COUNT
    assert [m["id"] for m in own[-4:]] == [m.id for m in [*hidden, shown]]


@pytest.mark.django_db
def test_list_returns_video_display_status_none_past_timeouts_as_failed(client, alice, room, aws):
    message = Message.objects.create(room=room, sender=alice, body="")
    video = {"kind": "video", "content_type": "video/mp4", "status": AttachmentStatus.READY}
    stale = make_attachment(message, **video)
    set_created_at(stale, timedelta(hours=2, minutes=1))
    compressing = make_attachment(message, **video)
    set_created_at(compressing, timedelta(hours=1, minutes=59))
    image = make_attachment(message, status=AttachmentStatus.READY)
    set_created_at(image, timedelta(hours=2, minutes=1))
    infected = make_attachment(message, **{**video, "status": AttachmentStatus.INFECTED})
    set_created_at(infected, timedelta(hours=2, minutes=1))
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/messages/")

    listed = {a["id"]: a for a in response.json()[0]["attachments"]}
    assert listed[str(infected.id)]["display_status"] == "none"
    assert (listed[str(stale.id)]["status"], listed[str(stale.id)]["display_status"]) == (
        "ready",
        "failed",
    )
    assert listed[str(compressing.id)]["display_status"] == "none"
    assert listed[str(image.id)]["display_status"] == "none"
    assert display_statuses(stale, compressing) == ["none", "none"]


INTERNAL_TOKEN = "test-internal-token"
RESULTS_PATH = "/api/internal/attachments/results/"


@pytest.fixture
def internal_token(settings):
    settings.INTERNAL_API_TOKEN = INTERNAL_TOKEN
    return INTERNAL_TOKEN


def post_results(message, results, token=INTERNAL_TOKEN, client=None):
    headers = {} if token is None else {"X-Internal-Token": token}
    return (client or Client()).post(
        RESULTS_PATH,
        {"message_id": message.id, "results": results},
        content_type="application/json",
        headers=headers,
    )


def result(attachment, **fields):
    return {"id": str(attachment.id), **fields}


def display_statuses(*items):
    return [Attachment.objects.get(pk=item.pk).display_status for item in items]


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
def test_results_update_attachments_and_broadcast_after_commit(
    client, alice, room, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    image = make_attachment(message, status=AttachmentStatus.PROCESSING)
    pdf = make_attachment(
        message, kind="pdf", content_type="application/pdf", status=AttachmentStatus.PROCESSING
    )
    infected = make_attachment(message, status=AttachmentStatus.PROCESSING)
    failed = make_attachment(message, status=AttachmentStatus.PROCESSING)

    # セッションも CSRF のトークンもない呼び出しを受ける
    with django_capture_on_commit_callbacks() as callbacks:
        response = post_results(
            message,
            [
                result(image, status="ready", display_status="ready"),
                result(pdf, status="ready", display_status="ready"),
                result(infected, status="infected"),
                result(failed, status="failed"),
            ],
            client=Client(enforce_csrf_checks=True),
        )
        assert updates == []

    assert response.status_code == 204
    assert len(callbacks) == 1
    callbacks[0]()
    assert statuses(image, pdf, infected, failed) == ["ready", "ready", "infected", "failed"]
    assert display_statuses(image, pdf) == ["ready", "ready"]

    client.force_login(alice)
    listed = client.get(f"/api/rooms/{room.id}/messages/").json()
    assert updates == [(room.id, listed[-1])]
    assert updates.visible == [[str(image.id), str(pdf.id)]]
    delivered = {a["id"]: a for a in updates[0][1]["attachments"]}
    assert url_key(delivered[str(image.id)]["display_url"]) == f"display/{room.id}/{image.id}.webp"
    assert url_key(delivered[str(pdf.id)]["thumbnail_url"]) == f"thumbnails/{room.id}/{pdf.id}.webp"
    for item in (infected, failed):
        assert delivered[str(item.id)]["thumbnail_url"] is None
        assert delivered[str(item.id)]["file_url"] is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    "token", [None, "", "wrong-token", INTERNAL_TOKEN + "x", INTERNAL_TOKEN.upper()]
)
def test_results_reject_missing_or_wrong_token(alice, room, internal_token, updates, token):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)

    response = post_results(message, [result(attachment, status="ready")], token=token)

    assert response.status_code == 403
    assert statuses(attachment) == ["processing"]
    assert updates == []


@pytest.mark.django_db
def test_results_reject_logged_in_user_without_token(client, alice, room, internal_token):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)
    client.force_login(alice)

    response = post_results(
        message, [result(attachment, status="ready")], token=None, client=client
    )

    assert response.status_code == 403
    assert statuses(attachment) == ["processing"]


@pytest.mark.django_db
def test_results_api_is_not_found_without_token_setting(alice, room, settings, updates):
    settings.INTERNAL_API_TOKEN = ""
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)

    for token in (None, "", INTERNAL_TOKEN):
        response = post_results(message, [result(attachment, status="ready")], token=token)
        assert response.status_code == 404

    assert statuses(attachment) == ["processing"]
    assert updates == []


@pytest.mark.django_db
def test_same_result_twice_changes_and_broadcasts_once(
    alice, room, aws, internal_token, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)
    results = [result(attachment, status="ready", display_status="ready")]

    with django_capture_on_commit_callbacks(execute=True) as first:
        assert post_results(message, results).status_code == 204
    with django_capture_on_commit_callbacks(execute=True) as second:
        assert post_results(message, results).status_code == 204

    assert len(first) == 1
    assert second == []
    assert len(updates) == 1
    assert statuses(attachment) == ["ready"]
    assert display_statuses(attachment) == ["ready"]


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
def test_video_status_then_display_status_broadcasts_twice(
    client, alice, room, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    video = make_attachment(
        message, kind="video", content_type="video/mp4", status=AttachmentStatus.PROCESSING
    )
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True):
        assert post_results(message, [result(video, status="ready")]).status_code == 204

    assert statuses(video) == ["ready"]
    assert display_statuses(video) == ["none"]
    assert len(updates) == 1
    thumbnail_ready = updates[0][1]["attachments"][0]
    assert (thumbnail_ready["status"], thumbnail_ready["display_status"]) == ("ready", "none")
    assert thumbnail_ready["thumbnail_url"] is None
    assert thumbnail_ready["display_url"] is None
    assert updates.visible[0] == []

    with django_capture_on_commit_callbacks(execute=True):
        assert post_results(message, [result(video, display_status="ready")]).status_code == 204

    assert display_statuses(video) == ["ready"]
    assert len(updates) == 2
    compressed = updates[1][1]["attachments"][0]
    assert compressed["display_status"] == "ready"
    assert url_key(compressed["display_url"]) == f"display/{room.id}/{video.id}.mp4"
    assert updates.visible[1] == [str(video.id)]
    listed = client.get(f"/api/rooms/{room.id}/messages/").json()[-1]
    assert updates[1][0] == room.id
    assert without_signatures(updates[1][1]) == without_signatures(listed)


@pytest.mark.django_db
def test_results_ignore_changes_out_of_rules(
    alice, room, aws, internal_token, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    ready = make_attachment(message, status=AttachmentStatus.READY)
    uploading = make_attachment(message)
    processing = make_attachment(
        message, kind="video", content_type="video/mp4", status=AttachmentStatus.PROCESSING
    )
    display_failed = make_attachment(
        message,
        kind="video",
        content_type="video/mp4",
        status=AttachmentStatus.READY,
        display_status=AttachmentDisplayStatus.FAILED,
    )
    infected = make_attachment(message, status=AttachmentStatus.INFECTED)
    other_message = Message.objects.create(room=room, sender=alice, body="")
    elsewhere = make_attachment(other_message, status=AttachmentStatus.PROCESSING)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        first = post_results(
            message,
            [
                result(ready, status="failed"),
                result(uploading, status="ready"),
                result(processing, display_status="ready"),
            ],
        )
        second = post_results(
            message,
            [
                result(display_failed, display_status="ready"),
                result(infected, status="ready", display_status="ready"),
                result(elsewhere, status="ready"),
            ],
        )

    assert first.status_code == second.status_code == 204
    assert callbacks == []
    assert updates == []
    assert statuses(ready, uploading, processing, display_failed, infected, elsewhere) == [
        "ready",
        "uploading",
        "processing",
        "ready",
        "infected",
        "processing",
    ]
    assert display_statuses(ready, processing, display_failed, infected) == [
        "none",
        "none",
        "failed",
        "none",
    ]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "results",
    [
        pytest.param([], id="結果がない"),
        pytest.param([{"id": "not-a-uuid", "status": "ready"}], id="idがUUIDでない"),
        pytest.param([{"status": "ready"}], id="idがない"),
    ],
)
def test_results_reject_invalid_body(alice, room, internal_token, results):
    message = Message.objects.create(room=room, sender=alice, body="")

    assert post_results(message, results).status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({}, id="statusもdisplay_statusもない"),
        pytest.param({"status": "processing"}, id="statusがprocessing"),
        pytest.param({"display_status": "none"}, id="display_statusがnone"),
    ],
)
def test_results_reject_invalid_values(alice, room, internal_token, updates, fields):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)

    response = post_results(message, [result(attachment, **fields)])

    assert response.status_code == 400
    assert statuses(attachment) == ["processing"]
    assert updates == []


@pytest.mark.django_db
def test_results_for_missing_message_are_not_found(alice, room, internal_token, updates):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)

    response = post_results(
        SimpleNamespace(id=message.id + 1), [result(attachment, status="ready")]
    )

    assert response.status_code == 404
    assert statuses(attachment) == ["processing"]


SCAN_RESULTS_PATH = "/api/internal/attachments/scan-results/"
SCAN_STATUSES = ["NO_THREATS_FOUND", "THREATS_FOUND", "UNSUPPORTED", "ACCESS_DENIED", "FAILED"]


def post_scan_result(key, scan_status="NO_THREATS_FOUND", token=INTERNAL_TOKEN, client=None):
    headers = {} if token is None else {"X-Internal-Token": token}
    return (client or Client()).post(
        SCAN_RESULTS_PATH,
        {"key": key, "scan_status": scan_status},
        content_type="application/json",
        headers=headers,
    )


def scanned(attachment, scan_status="NO_THREATS_FOUND"):
    return post_scan_result(original(attachment.message.room, attachment), scan_status)


@pytest.mark.django_db
@pytest.mark.usefixtures("internal_token")
@pytest.mark.parametrize("scan_status", SCAN_STATUSES)
def test_scan_result_then_complete_starts_execution_once(
    client, room, aws, updates, django_capture_on_commit_callbacks, scan_status
):
    alice = room.created_by
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message)
    client.force_login(alice)

    # セッションも CSRF のトークンもない呼び出しを受ける
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        response = post_scan_result(
            original(room, attachment), scan_status, client=Client(enforce_csrf_checks=True)
        )

    assert response.status_code == 204
    assert callbacks == []
    assert statuses(attachment) == ["uploading"]
    assert scan_statuses(attachment) == [scan_status]

    expect_uploaded(aws, attachment)
    expect_execution(aws, attachment, scan_status)
    with django_capture_on_commit_callbacks(execute=True):
        assert complete(client, message, uploaded=[attachment.id]).status_code == 200

    assert statuses(attachment) == ["processing"]
    assert len(updates) == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("internal_token")
@pytest.mark.parametrize("scan_status", SCAN_STATUSES)
def test_complete_then_scan_result_starts_execution_once(
    client, room, aws, updates, django_capture_on_commit_callbacks, scan_status
):
    alice = room.created_by
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message)
    client.force_login(alice)

    expect_uploaded(aws, attachment)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert complete(client, message, uploaded=[attachment.id]).status_code == 200

    # 配信だけで、実行は始めない
    assert len(callbacks) == 1
    assert statuses(attachment) == ["processing"]

    expect_execution(aws, attachment, scan_status)
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert scanned(attachment, scan_status).status_code == 204

    assert len(callbacks) == 1
    assert statuses(attachment) == ["processing"]
    assert scan_statuses(attachment) == [scan_status]
    # 検査の結果の記録は、画面に出す値を変えないので配らない
    assert len(updates) == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("internal_token")
def test_same_scan_result_twice_starts_execution_once(
    client, alice, room, aws, django_capture_on_commit_callbacks, caplog
):
    message = Message.objects.create(room=room, sender=alice, body="")
    before_complete = make_attachment(message)
    after_complete = make_attachment(message)
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert scanned(before_complete).status_code == 204
        assert scanned(before_complete, "THREATS_FOUND").status_code == 204
    assert callbacks == []
    assert scan_statuses(before_complete) == ["NO_THREATS_FOUND"]

    expect_uploaded(aws, before_complete)
    expect_uploaded(aws, after_complete)
    expect_execution(aws, before_complete)
    with django_capture_on_commit_callbacks(execute=True):
        response = complete(client, message, uploaded=[before_complete.id, after_complete.id])
    assert response.status_code == 200

    expect_execution(aws, after_complete)
    with (
        caplog.at_level(logging.INFO, logger="apps.rooms.attachments"),
        django_capture_on_commit_callbacks(execute=True) as callbacks,
    ):
        assert scanned(after_complete).status_code == 204
        assert scanned(after_complete).status_code == 204
        assert scanned(before_complete).status_code == 204

    assert len(callbacks) == 1
    assert scan_statuses(before_complete, after_complete) == ["NO_THREATS_FOUND"] * 2
    assert any(f"id={after_complete.id}" in r.getMessage() for r in caplog.records)


@pytest.mark.django_db
@pytest.mark.usefixtures("internal_token")
def test_two_attachments_scanned_at_different_times_start_one_execution_each(
    client, alice, room, aws, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    image = make_attachment(message)
    video = make_attachment(message, kind="video", content_type="video/mp4")
    client.force_login(alice)

    with django_capture_on_commit_callbacks(execute=True):
        assert scanned(image).status_code == 204

    expect_uploaded(aws, image)
    expect_uploaded(aws, video)
    expect_execution(aws, image)
    with django_capture_on_commit_callbacks(execute=True):
        response = complete(client, message, uploaded=[image.id, video.id])
    assert response.status_code == 200
    assert statuses(image, video) == ["processing", "processing"]

    expect_execution(aws, video, "THREATS_FOUND")
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert scanned(video, "THREATS_FOUND").status_code == 204

    assert len(callbacks) == 1
    assert scan_statuses(image, video) == ["NO_THREATS_FOUND", "THREATS_FOUND"]
    assert len(updates) == 1


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
def test_scan_result_for_unknown_key_does_nothing(
    alice, bob, room, updates, django_capture_on_commit_callbacks, caplog
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)
    other_room = Room.objects.create(name="other", created_by=bob)
    keys = [
        f"attachments/{other_room.id}/{attachment.id}",
        f"attachments/{room.id}/6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10",
        f"attachments/{room.id}/not-a-uuid-not-a-uuid-not-a-uuid-xxx",
        f"attachments/{room.id}/{attachment.id}/extra",
        f"thumbnails/{room.id}/{attachment.id}",
        "malware-protection-resource-validation-object",
    ]

    with (
        caplog.at_level(logging.WARNING, logger="apps.rooms.attachments"),
        django_capture_on_commit_callbacks(execute=True) as callbacks,
    ):
        for key in keys:
            assert post_scan_result(key).status_code == 204

    assert callbacks == []
    assert updates == []
    assert scan_statuses(attachment) == [""]
    assert len(caplog.records) == len(keys)


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"status": AttachmentStatus.FAILED}, id="failed"),
        pytest.param({"status": AttachmentStatus.READY}, id="ready"),
        pytest.param({"status": AttachmentStatus.INFECTED}, id="infected"),
    ],
)
def test_scan_result_for_finished_attachment_is_not_recorded(
    alice, room, updates, django_capture_on_commit_callbacks, fields
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, **fields)

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert scanned(attachment).status_code == 204

    assert callbacks == []
    assert updates == []
    assert scan_statuses(attachment) == [""]


@pytest.mark.django_db
@pytest.mark.usefixtures("internal_token")
def test_scan_result_marks_failed_and_broadcasts_when_execution_cannot_start(
    client, alice, room, aws, updates, django_capture_on_commit_callbacks
):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)
    aws.sfn.add_client_error("start_execution", service_error_code="ServiceUnavailable")

    with django_capture_on_commit_callbacks(execute=True):
        assert scanned(attachment).status_code == 204

    assert statuses(attachment) == ["failed"]
    client.force_login(alice)
    listed = client.get(f"/api/rooms/{room.id}/messages/").json()
    assert updates == [(room.id, listed[-1])]


@pytest.mark.django_db
@pytest.mark.parametrize("token", [None, "", "wrong-token", INTERNAL_TOKEN.upper()])
def test_scan_results_reject_missing_or_wrong_token(alice, room, internal_token, token):
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)

    response = post_scan_result(original(room, attachment), token=token)

    assert response.status_code == 403
    assert scan_statuses(attachment) == [""]


@pytest.mark.django_db
def test_scan_results_api_is_not_found_without_token_setting(alice, room, settings):
    settings.INTERNAL_API_TOKEN = ""
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = make_attachment(message, status=AttachmentStatus.PROCESSING)

    for token in (None, "", INTERNAL_TOKEN):
        assert post_scan_result(original(room, attachment), token=token).status_code == 404

    assert scan_statuses(attachment) == [""]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"scan_status": "NO_THREATS_FOUND"}, id="keyがない"),
        pytest.param({"key": "attachments/1/x"}, id="scan_statusがない"),
        pytest.param({"key": "attachments/1/x", "scan_status": ""}, id="scan_statusが空"),
        pytest.param({"key": "attachments/1/x", "scan_status": "SKIPPED"}, id="scan_statusが違う"),
    ],
)
def test_scan_results_reject_invalid_body(internal_token, body):
    response = Client().post(
        SCAN_RESULTS_PATH,
        body,
        content_type="application/json",
        headers={"X-Internal-Token": internal_token},
    )

    assert response.status_code == 400
