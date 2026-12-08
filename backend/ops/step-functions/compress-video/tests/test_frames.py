import io
import subprocess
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


def test_frame_at_one_second_is_used(make_color_video, ffmpeg):
    video = make_color_video("a.mp4", colors=("red", "blue"))

    frame = frames.extract_frame(video, ffmpeg)

    assert frame.size == (640, 360)
    assert_close(center_color(frame), BLUE)


def test_first_frame_is_used_for_video_shorter_than_one_second(make_color_video, ffmpeg):
    video = make_color_video("short.mp4", seconds=0.4)

    frame = frames.extract_frame(video, ffmpeg)

    assert_close(center_color(frame), RED)


def test_quicktime_is_accepted(make_color_video, ffmpeg):
    video = make_color_video("a.mov", colors=("red", "blue"))

    frame = frames.extract_frame(video, ffmpeg)

    assert_close(center_color(frame), BLUE)


@pytest.mark.parametrize(
    ("size", "expected"),
    [("640x360", (400, 225)), ("360x640", (225, 400)), ("320x240", (320, 240))],
)
def test_thumbnail_is_resized_webp_without_metadata(make_color_video, ffmpeg, size, expected):
    video = make_color_video(
        "a.mp4",
        size=size,
        extra_args=("-metadata", "location=+35.6812+139.7671/", "-metadata", "title=secret"),
    )

    thumbnail = Image.open(io.BytesIO(webp.to_thumbnail_webp(frames.extract_frame(video, ffmpeg))))

    assert thumbnail.format == "WEBP"
    assert thumbnail.size == expected
    assert len(thumbnail.getexif()) == 0
    assert "exif" not in thumbnail.info
    assert "xmp" not in thumbnail.info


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

    with pytest.raises(frames.FrameError):
        frames.extract_frame(source, ffmpeg)


def test_truncated_video_is_rejected(make_color_video, ffmpeg, tmp_path):
    video = make_color_video("a.mp4", colors=("red", "blue"))
    source = write(tmp_path / "truncated.mp4", video.read_bytes()[:1000])

    with pytest.raises(frames.FrameError):
        frames.extract_frame(source, ffmpeg)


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

    with pytest.raises(frames.FrameError):
        frames.extract_frame(audio, ffmpeg)


def test_ffmpeg_timeout_is_rejected(monkeypatch, tmp_path):
    def run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])

    monkeypatch.setattr(frames.subprocess, "run", run)

    with pytest.raises(frames.FrameError, match="秒で終わらなかった"):
        frames.extract_frame(tmp_path / "a.mp4", "ffmpeg")


def test_broken_frame_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(
        frames.subprocess,
        "run",
        lambda command, **_: subprocess.CompletedProcess(
            command, 0, stdout=b"\x89PNG broken", stderr=b""
        ),
    )

    with pytest.raises(frames.FrameError):
        frames.extract_frame(tmp_path / "a.mp4", "ffmpeg")
