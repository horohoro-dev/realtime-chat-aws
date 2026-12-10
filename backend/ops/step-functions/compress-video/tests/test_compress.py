import os
import subprocess
import sys
from pathlib import Path

import pytest

import compress

SECRETS = ("secret-title", "SecretHandler", "+35.6812+139.7671")


def streams_by_type(info: dict) -> dict[str, dict]:
    return {stream["codec_type"]: stream for stream in info["streams"]}


def compress_to(source: Path, ffmpeg: str) -> Path:
    output = source.with_name(f"{source.stem}-display.mp4")
    compress.compress_video(source, output, ffmpeg)
    return output


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        pytest.param("1920x1080", (1280, 720), id="landscape"),
        pytest.param("1080x1920", (720, 1280), id="portrait"),
        pytest.param("2000x1000", (1280, 640), id="wide"),
    ],
)
def test_long_side_is_resized_to_1280_h264_aac_mp4(make_video, probe, ffmpeg, size, expected):
    output = compress_to(make_video("a.mp4", size=size), ffmpeg)

    info = probe(output)
    streams = streams_by_type(info)
    assert "mp4" in info["format"]["format_name"]
    assert info["format"]["tags"]["major_brand"] == "isom"
    assert streams["video"]["codec_name"] == "h264"
    assert (streams["video"]["width"], streams["video"]["height"]) == expected
    assert streams["video"]["pix_fmt"] == "yuv420p"
    assert streams["audio"]["codec_name"] == "aac"


def test_moov_is_placed_before_mdat(make_video, ffmpeg):
    output = compress_to(make_video("a.mp4"), ffmpeg)

    data = output.read_bytes()
    assert data.index(b"moov") < data.index(b"mdat")


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        pytest.param("640x360", (640, 360), id="landscape"),
        pytest.param("360x640", (360, 640), id="portrait"),
        pytest.param("1280x720", (1280, 720), id="just-1280"),
        pytest.param("322x242", (322, 242), id="small"),
    ],
)
def test_small_video_is_not_enlarged(make_video, probe, ffmpeg, size, expected):
    output = compress_to(make_video("a.mp4", size=size), ffmpeg)

    video = streams_by_type(probe(output))["video"]
    assert (video["width"], video["height"]) == expected


def test_quicktime_is_accepted(make_video, probe, ffmpeg):
    output = compress_to(make_video("a.mov", size="1920x1080"), ffmpeg)

    video = streams_by_type(probe(output))["video"]
    assert (video["codec_name"], video["width"], video["height"]) == ("h264", 1280, 720)


def test_video_without_audio_is_compressed(make_video, probe, ffmpeg):
    output = compress_to(make_video("a.mp4", audio=False), ffmpeg)

    assert [stream["codec_type"] for stream in probe(output)["streams"]] == ["video"]


def test_metadata_is_removed(make_video, probe, ffmpeg):
    source = make_video(
        "a.mov",
        extra_args=(
            "-metadata",
            "creation_time=2020-01-02T03:04:05Z",
            "-metadata",
            f"title={SECRETS[0]}",
            "-metadata",
            f"location={SECRETS[2]}/",
            "-metadata:s:v:0",
            f"handler_name={SECRETS[1]}",
            "-metadata:s:v:0",
            "creation_time=2020-01-02T03:04:05Z",
        ),
    )
    source_info = probe(source)
    assert source_info["format"]["tags"]["creation_time"].startswith("2020-01-02")
    assert source_info["format"]["tags"]["title"] == SECRETS[0]
    source_data = source.read_bytes()
    assert all(secret.encode() in source_data for secret in SECRETS)

    output = compress_to(source, ffmpeg)

    info = probe(output)
    tags = [info["format"].get("tags", {}), *(s.get("tags", {}) for s in info["streams"])]
    for tag in tags:
        assert not {"creation_time", "title", "location"} & tag.keys(), tag
    data = output.read_bytes()
    for secret in SECRETS:
        assert secret.encode() not in data
    assert b"Lavf" not in data


def write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, id="png-header"),
        pytest.param(b"%PDF-1.4\n%%EOF\n", id="pdf"),
        pytest.param(b"not a video", id="text"),
        pytest.param(b"", id="empty"),
    ],
)
def test_file_that_is_not_a_video_is_rejected(tmp_path, ffmpeg, data):
    source = write(tmp_path / "a.mp4", data)

    with pytest.raises(compress.CompressError):
        compress.compress_video(source, tmp_path / "out.mp4", ffmpeg)


def test_truncated_video_is_rejected(make_video, tmp_path, ffmpeg):
    video = make_video("a.mp4")
    source = write(tmp_path / "truncated.mp4", video.read_bytes()[:1000])

    with pytest.raises(compress.CompressError):
        compress.compress_video(source, tmp_path / "out.mp4", ffmpeg)


def test_file_without_video_stream_is_rejected(ffmpeg, tmp_path):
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

    with pytest.raises(compress.CompressError):
        compress.compress_video(audio, tmp_path / "out.mp4", ffmpeg)


def run_cli(ffmpeg: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603  テストの中で、圧縮の入口をコマンドとして動かす
        [sys.executable, compress.__file__, *args],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "FFMPEG_PATH": ffmpeg},
    )


def test_cli_compresses_local_file(make_video, probe, ffmpeg, tmp_path):
    source = make_video("a.mov", size="1920x1080")
    output = tmp_path / "out.mp4"

    result = run_cli(ffmpeg, str(source), str(output))

    assert result.returncode == 0, result.stderr
    assert streams_by_type(probe(output))["video"]["width"] == 1280


def test_cli_exits_with_non_zero_for_file_that_is_not_a_video(ffmpeg, tmp_path):
    source = write(tmp_path / "a.mp4", b"not a video")

    result = run_cli(ffmpeg, str(source), str(tmp_path / "out.mp4"))

    assert result.returncode != 0
    assert "ffmpeg failed" in result.stderr


def test_cli_exits_with_non_zero_without_arguments(ffmpeg):
    assert run_cli(ffmpeg).returncode != 0
