"""ffmpeg で、手元の動画のファイルから1コマを切り出す。S3 には触らない。"""

import io
import logging
import subprocess
from pathlib import Path

from PIL import Image

logger = logging.getLogger(__name__)

# 1秒目のコマを使う。1秒より短い動画は最初のコマを使う
SEEK_SECONDS = (1, 0)
# 1回の上限。位置を変えて最大2回動く。2回分と S3 の読み書きを、関数の時間の上限（900 秒）から
# compress.FFMPEG_TIMEOUT_SECONDS を引いた残りに収める
FFMPEG_TIMEOUT_SECONDS = 30
# ffmpeg のエラーの出力を、ログと例外に残す長さ
STDERR_LOG_LIMIT = 2000
# Pillow は、壊れたファイルや読めない形式で、OSError 以外の例外も出す
_PILLOW_READ_ERRORS = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


class FrameError(Exception):
    """動画から1コマを切り出せなかった。"""


def extract_frame(source: Path, ffmpeg: str) -> Image.Image:
    """手元の動画のファイル（MP4 か QuickTime）から1コマを切り出す。"""
    for seek in SEEK_SECONDS:
        png = _run_ffmpeg(source, seek, ffmpeg)
        if png:
            try:
                image = Image.open(io.BytesIO(png))
                image.load()
            except _PILLOW_READ_ERRORS as error:
                raise FrameError("切り出したコマを読めない") from error
            return image
    raise FrameError("動画からコマを切り出せない")


def _run_ffmpeg(source: Path, seek: int, ffmpeg: str) -> bytes:
    """ffmpeg で1コマを PNG にする。seek の位置にコマがなければ空のバイト列を返す。"""
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        str(seek),
        # video/mp4 と video/quicktime は、どちらも mov の形式。ほかの形式のファイルは読ませない
        "-f",
        "mov",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-frames:v",
        "1",
        "-map_metadata",
        "-1",
        "-f",
        "image2pipe",
        "-c:v",
        "png",
        "pipe:1",
    ]
    try:
        result = subprocess.run(  # noqa: S603  引数はリストで渡し、シェルを通さない
            command, capture_output=True, timeout=FFMPEG_TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired as error:
        logger.error("ffmpeg timed out: seek=%s seconds=%s", seek, FFMPEG_TIMEOUT_SECONDS)
        raise FrameError(f"ffmpeg が {FFMPEG_TIMEOUT_SECONDS} 秒で終わらなかった") from error
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace")[:STDERR_LOG_LIMIT]
        logger.error(
            "ffmpeg failed: seek=%s returncode=%s stderr=%s", seek, result.returncode, stderr
        )
        raise FrameError(f"ffmpeg が {result.returncode} で終わった：{stderr}")
    return result.stdout
