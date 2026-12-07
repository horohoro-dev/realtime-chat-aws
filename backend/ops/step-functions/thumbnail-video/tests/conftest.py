import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest


@pytest.fixture
def ffmpeg() -> str:
    """PATH にある ffmpeg のパス。ffmpeg がなければ、このフィクスチャを使うテストを飛ばす。"""
    path = shutil.which("ffmpeg")
    if path is None:
        pytest.skip("ffmpeg がない")
    return path


@pytest.fixture
def make_video(tmp_path: Path, ffmpeg: str) -> Callable[..., Path]:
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
            "mpeg4",
            "-q:v",
            "2",
            *extra_args,
            str(path),
        ]
        subprocess.run(command, check=True)  # noqa: S603  テストの中で作る動画。引数はリストで渡す
        return path

    return make
