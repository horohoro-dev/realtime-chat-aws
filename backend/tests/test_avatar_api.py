import base64
import io
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest
from botocore.exceptions import ReadTimeoutError
from botocore.response import StreamingBody
from botocore.stub import Stubber
from django.db import connection
from django.test import Client

from apps.accounts import avatars
from apps.accounts.models import Avatar, AvatarStatus
from apps.rooms import attachments
from apps.rooms.attachments import MB
from apps.rooms.models import (
    Attachment,
    AttachmentKind,
    AttachmentStatus,
    Membership,
    Message,
    Room,
)

BUCKET = "rc-attachments-test"
REGION = "ap-northeast-1"
FUNCTION_NAME = "rc-avatar-image-test"
INTERNAL_TOKEN = "test-internal-token"
SCAN_RESULTS_PATH = "/api/internal/attachments/scan-results/"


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
def aws(settings, monkeypatch):
    """プロフィール画像の設定を入れ、S3 と Lambda の呼び出しを Stubber で置き換える。"""
    settings.ATTACHMENTS_BUCKET = BUCKET
    settings.AVATAR_FUNCTION_NAME = FUNCTION_NAME
    settings.AWS_REGION = REGION
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    attachments.s3_client.cache_clear()
    avatars.lambda_client.cache_clear()
    with (
        Stubber(attachments.s3_client()) as s3,
        Stubber(avatars.lambda_client()) as lambda_,
    ):
        yield SimpleNamespace(s3=s3, lambda_=lambda_)
        s3.assert_no_pending_responses()
        lambda_.assert_no_pending_responses()
    attachments.s3_client.cache_clear()
    avatars.lambda_client.cache_clear()


@pytest.fixture
def internal_token(settings):
    settings.INTERNAL_API_TOKEN = INTERNAL_TOKEN
    return INTERNAL_TOKEN


def start(client, content_type="image/png", size=1234):
    return client.post(
        "/api/me/avatar/",
        {"content_type": content_type, "size": size},
        content_type="application/json",
    )


def complete(client, avatar, *, uploaded=True):
    return client.post(
        f"/api/me/avatar/{avatar.id}/complete/",
        {"uploaded": uploaded},
        content_type="application/json",
    )


def make_avatar(user, **fields):
    defaults = {"content_type": "image/png", "size": 1234, "status": AvatarStatus.UPLOADING}
    return Avatar.objects.create(user=user, **{**defaults, **fields})


def set_age(avatar, *, created=None, updated=None):
    now = datetime.now(UTC)
    fields = {}
    if created is not None:
        fields["created_at"] = now - created
    if updated is not None:
        fields["updated_at"] = now - updated
    Avatar.objects.filter(pk=avatar.pk).update(**fields)


def status_of(avatar):
    return Avatar.objects.get(pk=avatar.pk).status


def upload_key(avatar):
    return f"avatar-uploads/{avatar.user_id}/{avatar.id}"


def image_key(avatar):
    return f"avatars/{avatar.user_id}/{avatar.id}.webp"


def url_key(url):
    return urlparse(url).path.lstrip("/")


def expect_uploaded(aws, avatar, size=1234):
    aws.s3.add_response(
        "list_objects_v2",
        {"Contents": [{"Key": upload_key(avatar), "Size": size}]},
        {"Bucket": BUCKET, "Prefix": upload_key(avatar), "MaxKeys": 1},
    )


def payload(value):
    body = json.dumps(value).encode()
    return StreamingBody(io.BytesIO(body), len(body))


def invoke_params(avatar):
    return {
        "FunctionName": FUNCTION_NAME,
        "InvocationType": "RequestResponse",
        "Payload": json.dumps({"key": upload_key(avatar)}).encode(),
    }


def expect_invoke(aws, avatar):
    aws.lambda_.add_response(
        "invoke",
        {"StatusCode": 200, "Payload": payload({"key": image_key(avatar)})},
        invoke_params(avatar),
    )


def expect_delete(aws, avatar):
    aws.s3.add_response("delete_object", {}, {"Bucket": BUCKET, "Key": image_key(avatar)})


def give_avatar(user, **fields):
    avatar = make_avatar(user, status=AvatarStatus.READY, **fields)
    user.avatar = avatar
    user.save(update_fields=["avatar"])
    return avatar


# --- 自分の情報と利用者の形 ---


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("bucket", "function_name", "enabled"),
    [
        (BUCKET, FUNCTION_NAME, True),
        (BUCKET, "", False),
        ("", FUNCTION_NAME, False),
    ],
)
def test_me_reports_avatar_enabled_only_with_bucket_and_function(
    client, alice, settings, bucket, function_name, enabled
):
    settings.ATTACHMENTS_BUCKET = bucket
    settings.AVATAR_FUNCTION_NAME = function_name
    client.force_login(alice)

    body = client.get("/api/me/").json()

    assert body["avatar_enabled"] is enabled
    assert body["avatar_url"] is None


@pytest.mark.django_db
def test_me_and_user_shape_return_presigned_url_of_current_avatar(client, alice, bob, aws):
    avatar = give_avatar(alice)
    room = Room.objects.create(name="general", created_by=alice)
    Membership.objects.create(room=room, user=alice)
    Membership.objects.create(room=room, user=bob)
    Message.objects.create(room=room, sender=alice, body="こんにちは")
    client.force_login(bob)

    me = client.get("/api/me/").json()
    message = client.get(f"/api/rooms/{room.id}/messages/").json()[0]
    members = client.get(f"/api/rooms/{room.id}/members/").json()
    client.force_login(alice)
    patched = client.patch(
        "/api/me/", {"display_name": "アリス"}, content_type="application/json"
    ).json()

    assert me["avatar_url"] is None
    url = message["sender"]["avatar_url"]
    assert urlparse(url).netloc == f"{BUCKET}.s3.{REGION}.amazonaws.com"
    assert url_key(url) == image_key(avatar)
    assert "X-Amz-Expires=3600" in url
    assert url_key(members[0]["user"]["avatar_url"]) == image_key(avatar)
    assert members[1]["user"]["avatar_url"] is None
    assert url_key(patched["avatar_url"]) == image_key(avatar)
    assert patched["avatar_enabled"] is True


# --- 画像の変更を始める ---


@pytest.mark.django_db
def test_start_creates_uploading_avatar_with_presigned_post(client, alice, aws):
    client.force_login(alice)
    started_at = datetime.now(UTC)

    response = start(client, "image/webp", 10 * MB)

    assert response.status_code == 201
    avatar = Avatar.objects.get()
    assert (avatar.user, avatar.status, avatar.scan_status) == (alice, "uploading", "")
    assert (avatar.content_type, avatar.size) == ("image/webp", 10 * MB)
    body = response.json()
    assert body["id"] == str(avatar.id)
    upload = body["upload"]
    assert upload["url"] == f"https://{BUCKET}.s3.{REGION}.amazonaws.com/"
    assert upload["fields"]["key"] == f"avatar-uploads/{alice.pk}/{avatar.id}"
    assert upload["fields"]["Content-Type"] == "image/webp"
    policy = json.loads(base64.b64decode(upload["fields"]["policy"]))
    assert {"Content-Type": "image/webp"} in policy["conditions"]
    assert ["content-length-range", 1, 10 * MB] in policy["conditions"]
    assert {"key": upload_key(avatar)} in policy["conditions"]
    expiration = datetime.fromisoformat(policy["expiration"])
    assert timedelta(minutes=14) < expiration - started_at <= timedelta(minutes=15, seconds=5)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("content_type", "size"),
    [
        pytest.param("image/png", 11 * MB, id="11MB"),
        pytest.param("image/png", 10 * MB + 1, id="10MBを1バイト超える"),
        pytest.param("image/svg+xml", 1234, id="SVG"),
        pytest.param("application/pdf", 1234, id="PDF"),
        pytest.param("image/png", 0, id="空のファイル"),
    ],
)
def test_start_rejects_out_of_rules(client, alice, aws, content_type, size):
    client.force_login(alice)

    response = start(client, content_type, size)

    assert response.status_code == 400
    assert not Avatar.objects.exists()


@pytest.mark.django_db
def test_eleventh_start_within_an_hour_is_rejected_with_429(client, alice, bob, aws):
    old = make_avatar(alice, status=AvatarStatus.FAILED)
    set_age(old, created=timedelta(hours=1, seconds=1))
    make_avatar(bob)
    client.force_login(alice)

    for _ in range(10):
        assert start(client).status_code == 201
    response = start(client)

    assert response.status_code == 429
    assert Avatar.objects.filter(user=alice).count() == 11


@pytest.mark.django_db
def test_avatar_api_is_unavailable_without_settings(client, alice, settings):
    settings.ATTACHMENTS_BUCKET = BUCKET
    settings.AVATAR_FUNCTION_NAME = ""
    avatar = make_avatar(alice)
    client.force_login(alice)

    assert start(client).status_code == 503
    assert complete(client, avatar).status_code == 503
    assert Avatar.objects.count() == 1
    assert status_of(avatar) == "uploading"


@pytest.mark.django_db
def test_avatar_api_requires_login(alice, aws):
    avatar = make_avatar(alice)
    client = Client()

    assert start(client).status_code == 403
    assert complete(client, avatar).status_code == 403
    assert client.delete("/api/me/avatar/").status_code == 403


# --- 画像の変更を終える（呼んだときの状態ごと） ---


@pytest.mark.django_db
def test_uploading_not_uploaded_becomes_failed(client, alice, aws):
    avatar = make_avatar(alice)
    client.force_login(alice)

    response = complete(client, avatar, uploaded=False)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"


@pytest.mark.django_db
def test_uploading_uploaded_becomes_scanning_without_scan_result(client, alice, aws):
    avatar = make_avatar(alice)
    client.force_login(alice)
    expect_uploaded(aws, avatar)

    response = complete(client, avatar)

    assert response.status_code == 202
    assert response.json() == {"status": "scanning"}
    assert status_of(avatar) == "scanning"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "contents",
    [
        pytest.param([{"Key": "x", "Size": 1234}], id="ファイルがない"),
        pytest.param(None, id="大きさが違う"),
    ],
)
def test_uploading_with_mismatched_upload_becomes_failed(client, alice, aws, contents):
    avatar = make_avatar(alice)
    client.force_login(alice)
    listed = contents or [{"Key": upload_key(avatar), "Size": 999}]
    aws.s3.add_response(
        "list_objects_v2",
        {"Contents": listed},
        {"Bucket": BUCKET, "Prefix": upload_key(avatar), "MaxKeys": 1},
    )

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"


@pytest.mark.django_db
def test_uploading_with_scan_result_goes_on_to_processing_and_ready(client, alice, aws):
    avatar = make_avatar(alice, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    expect_uploaded(aws, avatar)
    expect_invoke(aws, avatar)

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert status_of(avatar) == "ready"


@pytest.mark.django_db
def test_scanning_without_scan_result_does_nothing(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING)
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 202
    assert response.json() == {"status": "scanning"}
    assert status_of(avatar) == "scanning"


@pytest.mark.django_db
def test_scanning_with_threats_found_becomes_infected(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="THREATS_FOUND")
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "infected"}
    assert status_of(avatar) == "infected"


@pytest.mark.django_db
@pytest.mark.parametrize("scan_status", ["UNSUPPORTED", "ACCESS_DENIED", "FAILED"])
def test_scanning_with_other_scan_result_becomes_failed(client, alice, aws, scan_status):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status=scan_status)
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"


@pytest.mark.django_db
def test_scanning_with_no_threats_found_invokes_lambda_and_becomes_ready(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    expect_invoke(aws, avatar)

    response = complete(client, avatar)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["me"]["id"] == alice.id
    assert body["me"]["avatar_enabled"] is True
    assert url_key(body["me"]["avatar_url"]) == image_key(avatar)
    assert status_of(avatar) == "ready"
    alice.refresh_from_db()
    assert alice.avatar_id == avatar.id


@pytest.mark.django_db
@pytest.mark.parametrize(
    "response_fields",
    [
        pytest.param(
            {
                "FunctionError": "Unhandled",
                "Payload": payload({"errorType": "UnreadableFileError"}),
            },
            id="FunctionError",
        ),
        pytest.param({"Payload": payload({"key": "avatars/other.webp"})}, id="出力のキーが違う"),
    ],
)
def test_scanning_with_lambda_error_becomes_failed(client, alice, aws, response_fields):
    current = give_avatar(alice)
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    aws.lambda_.add_response(
        "invoke", {"StatusCode": 200, **response_fields}, invoke_params(avatar)
    )
    expect_delete(aws, avatar)

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"
    alice.refresh_from_db()
    assert alice.avatar_id == current.id


@pytest.mark.django_db
def test_scanning_with_lambda_call_error_becomes_failed_and_deletes_its_image(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    aws.lambda_.add_client_error("invoke", service_error_code="TooManyRequestsException")
    expect_delete(aws, avatar)

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"


@pytest.mark.django_db
def test_lambda_read_timeout_becomes_failed_and_deletes_its_image(client, alice, aws, monkeypatch):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)

    def time_out(**_params):
        raise ReadTimeoutError(endpoint_url="https://lambda.example.test")

    monkeypatch.setattr(avatars.lambda_client(), "invoke", time_out)
    expect_delete(aws, avatar)

    response = complete(client, avatar)

    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"


@pytest.mark.django_db
def test_avatar_no_longer_processing_after_lambda_deletes_its_image(
    client, alice, aws, monkeypatch
):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)

    def fail_meanwhile(target):
        Avatar.objects.filter(pk=target.pk).update(status=AvatarStatus.FAILED)
        return True

    monkeypatch.setattr(avatars, "_invoke", fail_meanwhile)
    expect_delete(aws, avatar)

    response = complete(client, avatar)

    assert response.json() == {"status": "failed"}
    alice.refresh_from_db()
    assert alice.avatar_id is None


@pytest.mark.django_db
def test_older_avatar_finishing_last_is_not_attached(client, alice, aws):
    older = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    set_age(older, created=timedelta(minutes=2))
    newer = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    expect_invoke(aws, newer)
    assert complete(client, newer).json()["status"] == "ready"

    expect_invoke(aws, older)
    expect_delete(aws, older)
    response = complete(client, older)

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert status_of(older) == "ready"
    alice.refresh_from_db()
    assert alice.avatar_id == newer.id
    assert url_key(response.json()["me"]["avatar_url"]) == image_key(newer)


@pytest.mark.django_db
def test_processing_does_nothing(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.PROCESSING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 202
    assert response.json() == {"status": "processing"}
    assert status_of(avatar) == "processing"


@pytest.mark.django_db
@pytest.mark.parametrize("finished", ["ready", "infected", "failed"])
def test_finished_avatar_returns_current_status(client, alice, aws, finished):
    avatar = make_avatar(alice, status=finished, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)

    response = complete(client, avatar, uploaded=False)

    assert response.status_code == 200
    assert response.json()["status"] == finished
    assert status_of(avatar) == finished


@pytest.mark.django_db
def test_lambda_client_does_not_retry_and_waits_40_seconds(aws):
    config = avatars.lambda_client().meta.config

    # botocore は再試行の回数 max_attempts を、最初の呼び出しを含む total_max_attempts に直す
    assert config.retries["total_max_attempts"] == 1
    assert config.read_timeout == 40


@pytest.mark.django_db
def test_two_sequential_completes_invoke_lambda_once(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    expect_invoke(aws, avatar)

    first = complete(client, avatar)
    second = complete(client, avatar)

    assert first.json()["status"] == second.json()["status"] == "ready"
    assert status_of(avatar) == "ready"


@pytest.mark.django_db(transaction=True)
def test_two_concurrent_completes_invoke_lambda_once(alice, aws, monkeypatch):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    invoked = []
    advance = avatars.advance

    def advance_slowly(target, *, uploaded):
        started = advance(target, uploaded=uploaded)
        # 行のロックを持ったまま待ち、もう1つの呼び出しをロックで待たせる
        time.sleep(0.3)
        return started

    def fake_invoke(target):
        invoked.append(target.id)
        return True

    monkeypatch.setattr(avatars, "advance", advance_slowly)
    monkeypatch.setattr(avatars, "_invoke", fake_invoke)

    def call():
        client = Client()
        client.force_login(alice)
        try:
            return complete(client, avatar).json()["status"]
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: call(), range(2)))

    assert invoked == [avatar.id]
    # 後の呼び出しが前の処理の後に届けば ready、途中なら processing を返す
    assert "ready" in results
    assert set(results) <= {"processing", "ready"}
    assert status_of(avatar) == "ready"


@pytest.mark.django_db
def test_complete_does_not_hold_row_lock_while_invoking_lambda(client, alice, aws, monkeypatch):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    # テストは全体を1つのトランザクションで包むので、その外側の深さと比べる
    outer_depth = len(connection.atomic_blocks)
    seen = []
    invoke = avatars._invoke

    def record_and_invoke(target):
        seen.append((len(connection.atomic_blocks), status_of(target)))
        return invoke(target)

    monkeypatch.setattr(avatars, "_invoke", record_and_invoke)
    expect_invoke(aws, avatar)

    assert complete(client, avatar).status_code == 200

    assert seen == [(outer_depth, "processing")]


@pytest.mark.django_db
def test_complete_of_other_users_avatar_is_not_found(client, alice, bob, aws):
    avatar = make_avatar(bob, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 404
    assert status_of(avatar) == "scanning"
    response = client.post(
        "/api/me/avatar/6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10/complete/",
        {"uploaded": True},
        content_type="application/json",
    )
    assert response.status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("body", [{}, {"uploaded": "maybe"}])
def test_complete_rejects_invalid_body(client, alice, aws, body):
    avatar = make_avatar(alice)
    client.force_login(alice)

    response = client.post(
        f"/api/me/avatar/{avatar.id}/complete/", body, content_type="application/json"
    )

    assert response.status_code == 400
    assert status_of(avatar) == "uploading"


# --- 時間切れ ---


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("status", "scan_status", "age"),
    [
        pytest.param("uploading", "", timedelta(minutes=15, seconds=1), id="uploading"),
        pytest.param("scanning", "", timedelta(minutes=5, seconds=1), id="scanning"),
        pytest.param(
            "scanning", "NO_THREATS_FOUND", timedelta(minutes=5, seconds=1), id="scanning検査済み"
        ),
        pytest.param(
            "processing", "NO_THREATS_FOUND", timedelta(minutes=5, seconds=1), id="processing"
        ),
    ],
)
def test_complete_marks_timed_out_avatar_failed(client, alice, aws, status, scan_status, age):
    avatar = make_avatar(alice, status=status, scan_status=scan_status)
    set_age(avatar, created=age, updated=age)
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    assert status_of(avatar) == "failed"


@pytest.mark.django_db
def test_timeouts_are_measured_from_last_status_change(client, alice, aws):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING)
    set_age(avatar, created=timedelta(minutes=30), updated=timedelta(minutes=4))
    client.force_login(alice)

    response = complete(client, avatar)

    assert response.status_code == 202
    assert status_of(avatar) == "scanning"


# --- 古い画像を消す ---


@pytest.mark.django_db
def test_replacing_avatar_deletes_old_image(client, alice, aws):
    old = give_avatar(alice)
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    expect_invoke(aws, avatar)
    expect_delete(aws, old)

    response = complete(client, avatar)

    assert response.status_code == 200
    alice.refresh_from_db()
    assert alice.avatar_id == avatar.id


@pytest.mark.django_db
def test_replacing_avatar_continues_when_old_image_cannot_be_deleted(client, alice, aws, caplog):
    old = give_avatar(alice)
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING, scan_status="NO_THREATS_FOUND")
    client.force_login(alice)
    expect_invoke(aws, avatar)
    aws.s3.add_client_error("delete_object", service_error_code="AccessDenied")

    with caplog.at_level(logging.ERROR, logger="apps.accounts.avatars"):
        response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    alice.refresh_from_db()
    assert alice.avatar_id == avatar.id
    assert any(str(old.id) in record.getMessage() for record in caplog.records)


@pytest.mark.django_db
def test_delete_removes_avatar_and_deletes_image(client, alice, aws):
    avatar = give_avatar(alice)
    client.force_login(alice)
    expect_delete(aws, avatar)

    response = client.delete("/api/me/avatar/")

    assert response.status_code == 204
    alice.refresh_from_db()
    assert alice.avatar_id is None
    assert client.get("/api/me/").json()["avatar_url"] is None


@pytest.mark.django_db
def test_delete_without_avatar_returns_204(client, alice, aws):
    client.force_login(alice)

    assert client.delete("/api/me/avatar/").status_code == 204


@pytest.mark.django_db
def test_delete_continues_when_image_cannot_be_deleted(client, alice, aws, caplog):
    avatar = give_avatar(alice)
    client.force_login(alice)
    aws.s3.add_client_error("delete_object", service_error_code="AccessDenied")

    with caplog.at_level(logging.ERROR, logger="apps.accounts.avatars"):
        response = client.delete("/api/me/avatar/")

    assert response.status_code == 204
    alice.refresh_from_db()
    assert alice.avatar_id is None
    assert any(str(avatar.id) in record.getMessage() for record in caplog.records)


@pytest.mark.django_db
def test_delete_during_change_prevents_later_complete_from_attaching(client, alice, aws):
    client.force_login(alice)
    avatar = Avatar.objects.get(pk=start(client).json()["id"])
    expect_uploaded(aws, avatar)
    assert complete(client, avatar).json() == {"status": "scanning"}

    assert client.delete("/api/me/avatar/").status_code == 204
    Avatar.objects.filter(pk=avatar.pk).update(scan_status="NO_THREATS_FOUND")
    response = complete(client, avatar)

    assert response.status_code == 200
    assert response.json() == {"status": "failed"}
    alice.refresh_from_db()
    assert alice.avatar_id is None


# --- 検査の結果 ---


def post_scan_result(key, scan_status="NO_THREATS_FOUND"):
    return Client(enforce_csrf_checks=True).post(
        SCAN_RESULTS_PATH,
        {"key": key, "scan_status": scan_status},
        content_type="application/json",
        headers={"X-Internal-Token": INTERNAL_TOKEN},
    )


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
@pytest.mark.parametrize("status", ["uploading", "scanning"])
def test_scan_result_for_avatar_upload_is_recorded_without_processing(status, alice):
    avatar = make_avatar(alice, status=status)

    response = post_scan_result(upload_key(avatar))

    assert response.status_code == 204
    recorded = Avatar.objects.get(pk=avatar.pk)
    assert (recorded.status, recorded.scan_status) == (status, "NO_THREATS_FOUND")


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
def test_scan_result_for_avatar_does_not_reset_status_change_time(alice):
    avatar = make_avatar(alice, status=AvatarStatus.SCANNING)
    set_age(avatar, updated=timedelta(minutes=4))
    before = Avatar.objects.get(pk=avatar.pk).updated_at

    assert post_scan_result(upload_key(avatar)).status_code == 204

    assert Avatar.objects.get(pk=avatar.pk).updated_at == before


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"status": "scanning", "scan_status": "THREATS_FOUND"}, id="検査済み"),
        pytest.param({"status": "processing"}, id="processing"),
        pytest.param({"status": "ready"}, id="ready"),
        pytest.param({"status": "infected"}, id="infected"),
        pytest.param({"status": "failed"}, id="failed"),
    ],
)
def test_scan_result_for_avatar_is_not_recorded_out_of_rules(alice, fields):
    avatar = make_avatar(alice, **fields)

    assert post_scan_result(upload_key(avatar)).status_code == 204

    assert Avatar.objects.get(pk=avatar.pk).scan_status == fields.get("scan_status", "")


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
def test_scan_result_for_unknown_avatar_key_does_nothing(alice, bob, caplog):
    avatar = make_avatar(alice)
    keys = [
        f"avatar-uploads/{bob.pk}/{avatar.id}",
        f"avatar-uploads/{alice.pk}/6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10",
        f"avatar-uploads/{alice.pk}/------------------------------------",
        f"avatar-uploads/{alice.pk}/{avatar.id}/extra",
        f"avatar-uploads/{avatar.id}",
    ]

    with caplog.at_level(logging.WARNING, logger="apps.accounts.avatars"):
        for key in keys:
            assert post_scan_result(key).status_code == 204

    assert Avatar.objects.get(pk=avatar.pk).scan_status == ""
    assert len(caplog.records) == len(keys)


@pytest.mark.django_db
@pytest.mark.usefixtures("aws", "internal_token")
def test_scan_result_for_attachment_is_still_recorded_as_attachment(alice):
    room = Room.objects.create(name="general", created_by=alice)
    message = Message.objects.create(room=room, sender=alice, body="")
    attachment = Attachment.objects.create(
        message=message,
        kind=AttachmentKind.IMAGE,
        content_type="image/png",
        size=1234,
        filename="a.png",
        status=AttachmentStatus.UPLOADING,
    )
    avatar = make_avatar(alice, id=attachment.id)

    response = post_scan_result(f"attachments/{room.id}/{attachment.id}", "THREATS_FOUND")

    assert response.status_code == 204
    assert Attachment.objects.get(pk=attachment.pk).scan_status == "THREATS_FOUND"
    assert Avatar.objects.get(pk=avatar.pk).scan_status == ""
