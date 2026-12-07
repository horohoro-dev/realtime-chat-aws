"""ffmpeg で動画から1コマを切り出す。S3 には触らない。"""

import io
import logging
import subprocess

from PIL import Image

logger = logging.getLogger(__name__)

# 1秒目のコマを使う。1秒より短い動画は最初のコマを使う
SEEK_SECONDS = (1, 0)
FFMPEG_TIMEOUT_SECONDS = 60
# ffmpeg のエラーの出力を、ログに残す長さ
STDERR_LOG_LIMIT = 2000


class UnreadableFileError(Exception):
    """中身を、添付の種類のファイルとして読めない。

    Step Functions は、Lambda の例外のクラスの名前をエラーの名前として受ける。
    このエラーは再試行しても結果が変わらないので、再試行の対象にしない。
    """


def extract_frame(source: str, ffmpeg: str) -> Image.Image:
    """動画（MP4 か QuickTime）から1コマを切り出す。

    source は手元のファイルのパスか、HTTP(S) の URL。ffmpeg は URL から必要な部分だけを読み、
    動画の全体をディスクに落とさない。
    """
    for seek in SEEK_SECONDS:
        png = _run_ffmpeg(source, seek, ffmpeg)
        if png:
            try:
                image = Image.open(io.BytesIO(png))
                image.load()
            except OSError as error:
                raise UnreadableFileError("切り出したコマを読めない") from error
            return image
    raise UnreadableFileError("動画からコマを切り出せない")


def _run_ffmpeg(source: str, seek: int, ffmpeg: str) -> bytes:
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
        source,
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
    result = subprocess.run(  # noqa: S603  引数はリストで渡し、シェルを通さない
        command, capture_output=True, timeout=FFMPEG_TIMEOUT_SECONDS, check=False
    )
    if result.returncode != 0:
        # 署名付き URL をログに残さない
        stderr = result.stderr.decode(errors="replace").replace(source, "<input>")
        logger.warning(
            "ffmpeg failed: seek=%s returncode=%s stderr=%s",
            seek,
            result.returncode,
            stderr[:STDERR_LOG_LIMIT],
        )
        return b""
    return result.stdout
