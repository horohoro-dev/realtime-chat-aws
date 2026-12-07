import io

import boto3
import pytest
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
        yield client, stubber
        stubber.assert_no_pending_responses()


def test_handler_puts_thumbnail(s3, make_video, ffmpeg, monkeypatch):
    client, stubber = s3
    video = make_video("a.mp4", colors=("red", "blue"))
    presigned = []

    def generate_presigned_url(operation, **kwargs):
        presigned.append((operation, kwargs["Params"]))
        return str(video)

    monkeypatch.setattr(client, "generate_presigned_url", generate_presigned_url)
    monkeypatch.setenv("FFMPEG_PATH", ffmpeg)
    bodies = []
    stubber.add_response(
        "put_object",
        {},
        {
            "Bucket": BUCKET,
            "Key": f"thumbnails/12/{ATTACHMENT_ID}.webp",
            "Body": ANY,
            "ContentType": "image/webp",
        },
    )
    client.meta.events.register(
        "before-parameter-build.s3.PutObject", lambda params, **_: bodies.append(params["Body"])
    )

    result = handler.handler({"id": ATTACHMENT_ID, "kind": "video", "key": KEY}, None)

    assert result == {"id": ATTACHMENT_ID, "status": "ready"}
    assert presigned == [("get_object", {"Bucket": BUCKET, "Key": KEY})]
    assert Image.open(io.BytesIO(bodies[0])).size == (400, 225)


def test_room_id_from_key_rejects_unexpected_key():
    with pytest.raises(ValueError, match="添付のキーの形が違う"):
        handler.room_id_from_key(f"thumbnails/12/{ATTACHMENT_ID}", ATTACHMENT_ID)
