import io

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber
from PIL import Image

import handler
import images

BUCKET = "rc-attachments-test"
AVATAR_ID = "6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10"
SOURCE_KEY = f"avatar-uploads/12/{AVATAR_ID}"
AVATAR_KEY = f"avatars/12/{AVATAR_ID}.webp"


@pytest.fixture
def s3(monkeypatch):
    # make test は、mk/aws.mk が export する AWS_PROFILE（手元にないプロファイル）を引き継ぐ
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    client = boto3.client(
        "s3",
        region_name="ap-northeast-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    monkeypatch.setattr(handler, "s3_client", lambda: client)
    monkeypatch.setenv("ATTACHMENTS_BUCKET", BUCKET)
    with Stubber(client) as stubber:
        yield stubber
        stubber.assert_no_pending_responses()


def add_get_object(s3: Stubber, data: bytes) -> None:
    s3.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(data), len(data))},
        {"Bucket": BUCKET, "Key": SOURCE_KEY},
    )


def add_delete_object(s3: Stubber) -> None:
    s3.add_response("delete_object", {}, {"Bucket": BUCKET, "Key": SOURCE_KEY})


def png(size: tuple[int, int]) -> bytes:
    output = io.BytesIO()
    Image.new("RGB", size).save(output, format="PNG")
    return output.getvalue()


def test_handler_puts_avatar_and_deletes_source(s3):
    add_get_object(s3, png((3000, 1500)))
    s3.add_response(
        "put_object",
        {},
        {"Bucket": BUCKET, "Key": AVATAR_KEY, "Body": ANY, "ContentType": "image/webp"},
    )
    add_delete_object(s3)

    result = handler.handler({"key": SOURCE_KEY}, None)

    assert result == {"key": AVATAR_KEY}


def test_handler_deletes_source_when_image_is_unreadable(s3):
    add_get_object(s3, b"not an image")
    add_delete_object(s3)

    with pytest.raises(images.UnreadableFileError):
        handler.handler({"key": SOURCE_KEY}, None)


def test_handler_deletes_source_when_put_fails(s3):
    add_get_object(s3, png((300, 300)))
    s3.add_client_error("put_object", service_error_code="InternalError")
    add_delete_object(s3)

    with pytest.raises(ClientError):
        handler.handler({"key": SOURCE_KEY}, None)


def test_handler_deletes_source_when_get_fails(s3):
    s3.add_client_error("get_object", service_error_code="NoSuchKey")
    add_delete_object(s3)

    with pytest.raises(ClientError):
        handler.handler({"key": SOURCE_KEY}, None)


def test_handler_returns_result_when_delete_fails(s3):
    add_get_object(s3, png((300, 300)))
    s3.add_response(
        "put_object",
        {},
        {"Bucket": BUCKET, "Key": AVATAR_KEY, "Body": ANY, "ContentType": "image/webp"},
    )
    s3.add_client_error("delete_object", service_error_code="InternalError")

    assert handler.handler({"key": SOURCE_KEY}, None) == {"key": AVATAR_KEY}


def test_handler_keeps_original_error_when_delete_fails(s3):
    add_get_object(s3, b"not an image")
    s3.add_client_error("delete_object", service_error_code="InternalError")

    with pytest.raises(images.UnreadableFileError):
        handler.handler({"key": SOURCE_KEY}, None)


@pytest.mark.parametrize(
    "key",
    [
        f"avatars/12/{AVATAR_ID}",
        f"avatar-uploads//{AVATAR_ID}",
        "avatar-uploads/12/",
        "avatar-uploads/12",
        f"avatar-uploads/12/{AVATAR_ID}/extra",
        f"attachments/12/{AVATAR_ID}",
    ],
)
def test_handler_rejects_unexpected_key_without_touching_s3(s3, key):
    with pytest.raises(ValueError, match="プロフィール画像のキーの形が違う"):
        handler.handler({"key": key}, None)


def test_ids_from_key():
    assert handler.ids_from_key(SOURCE_KEY) == ("12", AVATAR_ID)
