import io

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber
from PIL import Image

import handler

BUCKET = "rc-attachments-test"
ATTACHMENT_ID = "6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10"
KEY = f"attachments/12/{ATTACHMENT_ID}"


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


def test_handler_puts_display_and_thumbnail(s3):
    output = io.BytesIO()
    Image.new("RGB", (3000, 1500)).save(output, format="PNG")
    data = output.getvalue()
    s3.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(data), len(data))},
        {"Bucket": BUCKET, "Key": KEY},
    )
    for key in (f"display/12/{ATTACHMENT_ID}.webp", f"thumbnails/12/{ATTACHMENT_ID}.webp"):
        s3.add_response(
            "put_object",
            {},
            {"Bucket": BUCKET, "Key": key, "Body": ANY, "ContentType": "image/webp"},
        )

    result = handler.handler({"id": ATTACHMENT_ID, "kind": "image", "key": KEY}, None)

    assert result == {"id": ATTACHMENT_ID, "status": "ready", "display_status": "ready"}


@pytest.mark.parametrize(
    "key",
    [
        f"thumbnails/12/{ATTACHMENT_ID}",
        f"attachments//{ATTACHMENT_ID}",
        "attachments/12/another-id",
        f"attachments/12/{ATTACHMENT_ID}/extra",
    ],
)
def test_room_id_from_key_rejects_unexpected_key(key):
    with pytest.raises(ValueError, match="添付のキーの形が違う"):
        handler.room_id_from_key(key, ATTACHMENT_ID)


def test_room_id_from_key():
    assert handler.room_id_from_key(KEY, ATTACHMENT_ID) == "12"
