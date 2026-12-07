import io
import subprocess
import sys

import boto3
import pytest
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

import compress
import main

BUCKET = "rc-attachments-test"
ATTACHMENT_ID = "6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10"
SOURCE_KEY = f"attachments/12/{ATTACHMENT_ID}"
DISPLAY_KEY = f"display/12/{ATTACHMENT_ID}.mp4"


@pytest.fixture
def s3(monkeypatch, ffmpeg):
    # make test は、mk/aws.mk が export する AWS_PROFILE（手元にないプロファイル）を引き継ぐ
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    client = boto3.client(
        "s3",
        region_name="ap-northeast-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    monkeypatch.setattr(main, "s3_client", lambda: client)
    monkeypatch.setenv("ATTACHMENTS_BUCKET", BUCKET)
    monkeypatch.setenv("SOURCE_KEY", SOURCE_KEY)
    monkeypatch.setenv("DISPLAY_KEY", DISPLAY_KEY)
    monkeypatch.setenv("FFMPEG_PATH", ffmpeg)
    with Stubber(client) as stubber:
        yield client, stubber
        stubber.assert_no_pending_responses()


def add_get_object(stubber: Stubber, data: bytes) -> None:
    stubber.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(data), len(data)), "ContentLength": len(data)},
        {"Bucket": BUCKET, "Key": SOURCE_KEY},
    )


def test_main_puts_compressed_video(s3, make_video, probe, tmp_path):
    client, stubber = s3
    add_get_object(stubber, make_video("a.mov", size="1920x1080").read_bytes())
    stubber.add_response(
        "put_object",
        {},
        {"Bucket": BUCKET, "Key": DISPLAY_KEY, "Body": ANY, "ContentType": "video/mp4"},
    )
    bodies = []
    client.meta.events.register(
        "before-parameter-build.s3.PutObject",
        lambda params, **_: bodies.append(params["Body"].read()),
    )

    main.main()

    output = tmp_path / "put.mp4"
    output.write_bytes(bodies[0])
    video = next(s for s in probe(output)["streams"] if s["codec_type"] == "video")
    assert (video["codec_name"], video["width"], video["height"]) == ("h264", 1280, 720)


def test_main_does_not_put_when_compression_fails(s3):
    _, stubber = s3
    add_get_object(stubber, b"not a video")

    with pytest.raises(compress.CompressError):
        main.main()


@pytest.mark.parametrize(
    ("source_key", "display_key"),
    [
        pytest.param(f"thumbnails/12/{ATTACHMENT_ID}", DISPLAY_KEY, id="source-prefix"),
        pytest.param(f"attachments/12/{ATTACHMENT_ID}/x", DISPLAY_KEY, id="source-depth"),
        pytest.param(SOURCE_KEY, f"display/13/{ATTACHMENT_ID}.mp4", id="other-room"),
        pytest.param(SOURCE_KEY, f"display/12/{ATTACHMENT_ID}.webm", id="extension"),
        pytest.param(SOURCE_KEY, f"attachments/12/{ATTACHMENT_ID}", id="overwrite-source"),
    ],
)
def test_check_keys_rejects_unexpected_keys(source_key, display_key):
    with pytest.raises(ValueError, match="キー"):
        main.check_keys(source_key, display_key)


def test_main_exits_with_non_zero_without_environment_variables():
    result = subprocess.run(  # noqa: S603  テストの中で、タスクの入口をコマンドとして動かす
        [sys.executable, main.__file__],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": ""},
    )

    assert result.returncode != 0
    assert "ATTACHMENTS_BUCKET" in result.stderr
