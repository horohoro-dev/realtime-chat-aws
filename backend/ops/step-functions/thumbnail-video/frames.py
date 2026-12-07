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
# Lambda のベースイメージ（Amazon Linux 2023）の CA の証明書の束
DEFAULT_CA_FILE = "/etc/pki/tls/certs/ca-bundle.crt"
# ffmpeg のエラーの出力にこれらがあれば、入力の中身が mov の動画として読めない
_UNREADABLE_MESSAGES = (
    "Invalid data found when processing input",
    "moov atom not found",
    "matches no streams",
)
# Pillow は、壊れたファイルや読めない形式で、OSError 以外の例外も出す
_PILLOW_READ_ERRORS = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


class UnreadableFileError(Exception):
    """中身を、添付の種類のファイルとして読めない。

    Step Functions は、Lambda の例外のクラスの名前をエラーの名前として受ける。
    このエラーは再試行しても結果が変わらないので、再試行の対象にしない。
    """


class FfmpegFailedError(Exception):
    """ffmpeg が、入力の中身とは別の理由（S3 の 5xx、接続の切断、時間切れなど）で失敗した。

    一時的な失敗のことがあるので、Step Functions で再試行する。
    """


def extract_frame(source: str, ffmpeg: str, ca_file: str = DEFAULT_CA_FILE) -> Image.Image:
    """動画（MP4 か QuickTime）から1コマを切り出す。

    source は手元のファイルのパスか、HTTP(S) の URL。ffmpeg は URL から必要な部分だけを読み、
    動画の全体をディスクに落とさない。HTTPS の URL は、ca_file の CA でサーバーの証明書を確かめる。
    """
    for seek in SEEK_SECONDS:
        png = _run_ffmpeg(source, seek, ffmpeg, ca_file)
        if png:
            try:
                image = Image.open(io.BytesIO(png))
                image.load()
            except _PILLOW_READ_ERRORS as error:
                raise UnreadableFileError("切り出したコマを読めない") from error
            return image
    raise UnreadableFileError("動画からコマを切り出せない")


def _run_ffmpeg(source: str, seek: int, ffmpeg: str, ca_file: str) -> bytes:
    """ffmpeg で1コマを PNG にする。seek の位置にコマがなければ空のバイト列を返す。"""
    # ffmpeg の TLS は、ビルドによってはサーバーの証明書を確かめないのが既定になる
    tls_options = ["-tls_verify", "1", "-ca_file", ca_file] if source.startswith("https://") else []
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
        *tls_options,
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
    try:
        result = subprocess.run(  # noqa: S603  引数はリストで渡し、シェルを通さない
            command, capture_output=True, timeout=FFMPEG_TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired as error:
        raise FfmpegFailedError("ffmpeg が時間内に終わらない") from error
    if result.returncode == 0:
        return result.stdout
    # 署名付き URL をログに残さない
    stderr = result.stderr.decode(errors="replace").replace(source, "<input>")
    logger.warning(
        "ffmpeg failed: seek=%s returncode=%s stderr=%s",
        seek,
        result.returncode,
        stderr[:STDERR_LOG_LIMIT],
    )
    if any(message in stderr for message in _UNREADABLE_MESSAGES):
        raise UnreadableFileError("動画として読めない")
    raise FfmpegFailedError(f"ffmpeg が {result.returncode} で終わった")
