import io

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber
from PIL import Image

import compress
import frames
import handler

BUCKET = "rc-attachments-test"
ATTACHMENT_ID = "6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10"
SOURCE_KEY = f"attachments/12/{ATTACHMENT_ID}"
DISPLAY_KEY = f"display/12/{ATTACHMENT_ID}.mp4"
THUMBNAIL_KEY = f"thumbnails/12/{ATTACHMENT_ID}.webp"
EVENT = {"id": ATTACHMENT_ID, "kind": "video", "key": SOURCE_KEY}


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
    monkeypatch.setenv("FFMPEG_PATH", "ffmpeg")
    with Stubber(client) as stubber:
        yield client, stubber
        stubber.assert_no_pending_responses()


@pytest.fixture
def fake_ffmpeg(monkeypatch):
    """ffmpeg を動かさずに、1コマの切り出しと圧縮が成功したことにする。"""
    monkeypatch.setattr(frames, "extract_frame", lambda *_: Image.new("RGB", (640, 360)))
    monkeypatch.setattr(
        compress, "compress_video", lambda _source, output, _ffmpeg: output.write_bytes(b"mp4")
    )


def add_get_object(stubber: Stubber, data: bytes) -> None:
    stubber.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(data), len(data)), "ContentLength": len(data)},
        {"Bucket": BUCKET, "Key": SOURCE_KEY},
    )


def add_put_object(stubber: Stubber, key: str, content_type: str) -> None:
    stubber.add_response(
        "put_object",
        {},
        {"Bucket": BUCKET, "Key": key, "Body": ANY, "ContentType": content_type},
    )


def collect_put_bodies(client) -> dict[str, bytes]:
    bodies: dict[str, bytes] = {}

    def collect(params, **_):
        body = params["Body"]
        bodies[params["Key"]] = body if isinstance(body, bytes) else body.read()

    client.meta.events.register("before-parameter-build.s3.PutObject", collect)
    return bodies


def test_handler_puts_display_video_and_thumbnail(
    s3, make_video, probe, ffmpeg, tmp_path, monkeypatch
):
    client, stubber = s3
    monkeypatch.setenv("FFMPEG_PATH", ffmpeg)
    add_get_object(stubber, make_video("a.mov", size="1920x1080").read_bytes())
    add_put_object(stubber, DISPLAY_KEY, "video/mp4")
    add_put_object(stubber, THUMBNAIL_KEY, "image/webp")
    bodies = collect_put_bodies(client)

    result = handler.handler(EVENT, None)

    assert result == {"id": ATTACHMENT_ID, "status": "ready", "display_status": "ready"}
    output = tmp_path / "put.mp4"
    output.write_bytes(bodies[DISPLAY_KEY])
    video = next(s for s in probe(output)["streams"] if s["codec_type"] == "video")
    assert (video["codec_name"], video["width"], video["height"]) == ("h264", 1280, 720)
    thumbnail = Image.open(io.BytesIO(bodies[THUMBNAIL_KEY]))
    assert (thumbnail.format, thumbnail.size) == ("WEBP", (400, 225))


def test_handler_does_not_put_when_ffmpeg_cannot_read_video(s3, ffmpeg, monkeypatch):
    _, stubber = s3
    monkeypatch.setenv("FFMPEG_PATH", ffmpeg)
    add_get_object(stubber, b"not a video")

    with pytest.raises(handler.UnreadableFileError):
        handler.handler(EVENT, None)


@pytest.mark.parametrize(
    ("target", "error"),
    [
        pytest.param("extract_frame", frames.FrameError("x"), id="frame"),
        pytest.param("compress_video", compress.CompressError("x"), id="compress"),
    ],
)
def test_ffmpeg_failure_raises_unreadable_file_error(s3, fake_ffmpeg, monkeypatch, target, error):
    _, stubber = s3
    add_get_object(stubber, b"video")

    def fail(*_):
        raise error

    monkeypatch.setattr(frames if target == "extract_frame" else compress, target, fail)

    with pytest.raises(handler.UnreadableFileError) as raised:
        handler.handler(EVENT, None)
    assert raised.value.__cause__ is error


def test_s3_read_failure_raises_client_error(s3, fake_ffmpeg):
    _, stubber = s3
    stubber.add_client_error(
        "get_object",
        service_error_code="InternalError",
        http_status_code=500,
        expected_params={"Bucket": BUCKET, "Key": SOURCE_KEY},
    )

    with pytest.raises(ClientError):
        handler.handler(EVENT, None)


def test_s3_write_failure_raises_client_error(s3, fake_ffmpeg):
    _, stubber = s3
    add_get_object(stubber, b"video")
    stubber.add_client_error("put_object", service_error_code="InternalError", http_status_code=500)

    with pytest.raises(ClientError):
        handler.handler(EVENT, None)


@pytest.mark.parametrize(
    "event",
    [
        pytest.param({**EVENT, "key": f"thumbnails/12/{ATTACHMENT_ID}"}, id="prefix"),
        pytest.param({**EVENT, "key": f"attachments/12/{ATTACHMENT_ID}/x"}, id="depth"),
        pytest.param({**EVENT, "key": f"attachments//{ATTACHMENT_ID}"}, id="empty-room"),
        pytest.param({**EVENT, "id": "00000000-0000-0000-0000-000000000000"}, id="other-id"),
    ],
)
def test_handler_rejects_unexpected_key_without_touching_s3(s3, event):
    # Stubber は、応答を用意していない S3 の呼び出しを失敗させる
    with pytest.raises(ValueError, match="添付のキーの形が違う"):
        handler.handler(event, None)
