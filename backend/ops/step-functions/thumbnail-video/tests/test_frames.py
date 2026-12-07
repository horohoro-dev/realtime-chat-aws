import functools
import http.server
import io
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image

import frames
import webp

RED = (255, 0, 0)
BLUE = (0, 0, 255)


def assert_close(actual: tuple[int, ...], expected: tuple[int, ...], tolerance: int = 40) -> None:
    assert all(abs(a - e) <= tolerance for a, e in zip(actual, expected, strict=True)), actual


def center_color(image: Image.Image) -> tuple[int, ...]:
    rgb = image.convert("RGB")
    return rgb.getpixel((rgb.width // 2, rgb.height // 2))


def test_frame_at_one_second_is_used(make_video, ffmpeg):
    video = make_video("a.mp4", colors=("red", "blue"))

    frame = frames.extract_frame(str(video), ffmpeg)

    assert frame.size == (640, 360)
    assert_close(center_color(frame), BLUE)


def test_first_frame_is_used_for_video_shorter_than_one_second(make_video, ffmpeg):
    video = make_video("short.mp4", seconds=0.4)

    frame = frames.extract_frame(str(video), ffmpeg)

    assert_close(center_color(frame), RED)


def test_quicktime_is_accepted(make_video, ffmpeg):
    video = make_video("a.mov", colors=("red", "blue"))

    frame = frames.extract_frame(str(video), ffmpeg)

    assert_close(center_color(frame), BLUE)


@pytest.mark.parametrize(
    ("size", "expected"),
    [("640x360", (400, 225)), ("360x640", (225, 400)), ("320x240", (320, 240))],
)
def test_thumbnail_is_resized_webp_without_metadata(make_video, ffmpeg, size, expected):
    video = make_video(
        "a.mp4",
        size=size,
        extra_args=("-metadata", "location=+35.6812+139.7671/", "-metadata", "title=secret"),
    )

    thumbnail = Image.open(
        io.BytesIO(webp.to_thumbnail_webp(frames.extract_frame(str(video), ffmpeg)))
    )

    assert thumbnail.format == "WEBP"
    assert thumbnail.size == expected
    assert len(thumbnail.getexif()) == 0
    assert "exif" not in thumbnail.info
    assert "xmp" not in thumbnail.info


@pytest.fixture
def http_url(tmp_path: Path) -> Iterator[str]:
    """tmp_path のファイルを HTTP で配る。URL の末尾にファイルの名前を付けて使う。"""
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    thread.join()


def test_frame_is_read_from_url(make_video, ffmpeg, http_url):
    make_video("a.mp4", colors=("red", "blue"), extra_args=("-movflags", "+faststart"))

    frame = frames.extract_frame(f"{http_url}/a.mp4?X-Amz-Signature=dummy", ffmpeg)

    assert_close(center_color(frame), BLUE)


def write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def png_bytes() -> bytes:
    output = io.BytesIO()
    Image.new("RGB", (64, 64), RED).save(output, format="PNG")
    return output.getvalue()


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(png_bytes(), id="png"),
        pytest.param(b"%PDF-1.4\n%%EOF\n", id="pdf"),
        pytest.param(b"not a video", id="text"),
        pytest.param(b"", id="empty"),
    ],
)
def test_file_that_is_not_a_video_is_rejected(tmp_path, ffmpeg, data):
    source = write(tmp_path / "a.mp4", data)

    with pytest.raises(frames.UnreadableFileError):
        frames.extract_frame(str(source), ffmpeg)


def test_truncated_video_is_rejected(make_video, ffmpeg, tmp_path):
    video = make_video("a.mp4", colors=("red", "blue"))
    source = write(tmp_path / "truncated.mp4", video.read_bytes()[:1000])

    with pytest.raises(frames.UnreadableFileError):
        frames.extract_frame(str(source), ffmpeg)


def test_video_without_video_stream_is_rejected(ffmpeg, tmp_path):
    audio = tmp_path / "audio.mp4"
    subprocess.run(  # noqa: S603  テストの中で作る音声だけの動画。引数はリストで渡す
        [
            ffmpeg,
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=d=1",
            "-c:a",
            "aac",
            str(audio),
        ],
        check=True,
    )

    with pytest.raises(frames.UnreadableFileError):
        frames.extract_frame(str(audio), ffmpeg)


def test_unreachable_url_raises_retryable_error(ffmpeg):
    # 待ち受けていないポート
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.server_close()

    with pytest.raises(frames.FfmpegFailedError):
        frames.extract_frame(f"http://127.0.0.1:{port}/a.mp4", ffmpeg)


def test_server_error_raises_retryable_error(ffmpeg, http_url):
    # tmp_path にないファイルなので、サーバーは 404 を返す
    with pytest.raises(frames.FfmpegFailedError):
        frames.extract_frame(f"{http_url}/missing.mp4", ffmpeg)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "https://bucket.s3.amazonaws.com/a?X-Amz-Signature=x",
            ["-tls_verify", "1", "-ca_file", "/ca.crt"],
        ),
        ("http://127.0.0.1/a.mp4", []),
        ("video/a.mp4", []),
    ],
)
def test_tls_verification_is_enabled_only_for_https(monkeypatch, source, expected):
    commands = []

    def run(command, **_):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout=png_bytes(), stderr=b"")

    monkeypatch.setattr(frames.subprocess, "run", run)

    frames.extract_frame(source, "ffmpeg", ca_file="/ca.crt")

    [command] = commands
    options = command[command.index("mov") + 1 : command.index("-i")]
    assert options == expected
    assert command[command.index("-i") + 1] == source


def test_broken_frame_is_rejected(monkeypatch):
    monkeypatch.setattr(
        frames.subprocess,
        "run",
        lambda command, **_: subprocess.CompletedProcess(
            command, 0, stdout=b"\x89PNG broken", stderr=b""
        ),
    )

    with pytest.raises(frames.UnreadableFileError):
        frames.extract_frame("video/a.mp4", "ffmpeg")
