import json
import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest


@pytest.fixture(scope="session")
def ffmpeg() -> str:
    """OpenH264 のエンコーダーを持つ ffmpeg のパス。

    環境変数 FFMPEG_PATH があればそれを、なければ PATH にある ffmpeg を使う。
    OpenH264 を持つ ffmpeg がなければ、圧縮のテストはできない。
    手元では飛ばし、環境変数 COMPRESS_VIDEO_REQUIRE_FFMPEG が 1 のとき（Dockerfile の test の段。
    CI はこのイメージでテストを動かす）は失敗させる。
    """
    path = os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg")
    encoders = ""
    if path is not None:
        try:
            encoders = subprocess.run(  # noqa: S603  引数はリストで渡す
                [path, "-hide_banner", "-encoders"], capture_output=True, text=True, check=True
            ).stdout
        except (OSError, subprocess.CalledProcessError):
            encoders = ""
    if " libopenh264 " not in encoders:
        reason = (
            f"OpenH264 のエンコーダーを持つ ffmpeg がない（{path}）。"
            "make test-image でイメージの中でテストを動かすか、FFMPEG_PATH で ffmpeg を指定する"
        )
        if os.environ.get("COMPRESS_VIDEO_REQUIRE_FFMPEG") == "1":
            pytest.fail(reason)
        pytest.skip(reason)
    return path


@pytest.fixture(scope="session")
def ffprobe(ffmpeg: str) -> str:
    """ffmpeg と同じフォルダにある ffprobe のパス。"""
    path = Path(ffmpeg).with_name("ffprobe")
    if not path.exists():
        reason = f"{path} がない"
        if os.environ.get("COMPRESS_VIDEO_REQUIRE_FFMPEG") == "1":
            pytest.fail(reason)
        pytest.skip(reason)
    return str(path)


@pytest.fixture
def make_video(tmp_path: Path, ffmpeg: str) -> Callable[..., Path]:
    """ffmpeg のテスト用の映像と音声の入力（lavfi）で、動画のファイルを作る。

    形式は name の拡張子で決まる（.mp4 は MP4、.mov は QuickTime）。
    """

    def make(
        name: str,
        size: str = "640x360",
        seconds: float = 1,
        audio: bool = True,
        extra_args: tuple[str, ...] = (),
    ) -> Path:
        path = tmp_path / name
        inputs = ["-f", "lavfi", "-i", f"testsrc2=s={size}:r=25:d={seconds}"]
        if audio:
            inputs += ["-f", "lavfi", "-i", f"sine=f=440:sample_rate=48000:d={seconds}"]
        command = [
            ffmpeg,
            "-nostdin",
            "-loglevel",
            "error",
            *inputs,
            "-c:v",
            "libopenh264",
            "-pix_fmt",
            "yuv420p",
            *(["-c:a", "aac"] if audio else []),
            *extra_args,
            str(path),
        ]
        subprocess.run(command, check=True)  # noqa: S603  テストの中で作る動画。引数はリストで渡す
        return path

    return make


@pytest.fixture
def make_color_video(tmp_path: Path, ffmpeg: str) -> Callable[..., Path]:
    """ffmpeg のテスト用の映像の入力（lavfi）で、動画のファイルを作る。

    colors の色を、1色ずつ seconds 秒ずつ並べた動画になる。
    """

    def make(
        name: str,
        colors: tuple[str, ...] = ("red",),
        seconds: float = 1,
        size: str = "640x360",
        extra_args: tuple[str, ...] = (),
    ) -> Path:
        path = tmp_path / name
        inputs: list[str] = []
        for color in colors:
            inputs += ["-f", "lavfi", "-i", f"color=c={color}:s={size}:r=25:d={seconds}"]
        streams = "".join(f"[{index}:v]" for index in range(len(colors)))
        command = [
            ffmpeg,
            "-nostdin",
            "-loglevel",
            "error",
            *inputs,
            "-filter_complex",
            f"{streams}concat=n={len(colors)}:v=1[v]",
            "-map",
            "[v]",
            "-c:v",
            "libopenh264",
            "-pix_fmt",
            "yuv420p",
            *extra_args,
            str(path),
        ]
        subprocess.run(command, check=True)  # noqa: S603  テストの中で作る動画。引数はリストで渡す
        return path

    return make


@pytest.fixture
def probe(ffprobe: str) -> Callable[[Path], dict[str, Any]]:
    """ffprobe で、動画の形式とストリームの情報を JSON で読む。"""

    def run(path: Path) -> dict[str, Any]:
        result = subprocess.run(  # noqa: S603  引数はリストで渡す
            [
                ffprobe,
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            check=True,
        )
        return json.loads(result.stdout)

    return run
