"""ffmpeg で動画を、画面で再生する表示用の MP4（H.264 と AAC）に圧縮する。S3 には触らない。

手元のファイルを圧縮するときは、次のように動かす。失敗したら 0 以外で終わる。
    python compress.py <元の動画> <書き出す MP4>
"""

import logging
import os
import subprocess
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

MAX_SIDE = 1280
VIDEO_BITRATE = "2500k"
AUDIO_BITRATE = "128k"
# ffmpeg のエラーの出力を、ログと例外に残す長さ
STDERR_LOG_LIMIT = 2000
# ffmpeg の時間の上限。Lambda の関数の時間の上限（900 秒）から、元の動画のダウンロード、
# サムネイルの作成（frames.py）、S3 へのアップロードの分を引く。
# 関数が時間切れになる前に ffmpeg を止め、そのエラーを残す
FFMPEG_TIMEOUT_SECONDS = 780

# 長い辺だけを MAX_SIDE まで縮め、もう一方の辺は縦横の比から決める。小さい動画は大きくしない。
# H.264（yuv420p）は幅と高さが偶数でないと符号化できないので、偶数に切り下げる。
# 回転の情報を持つ動画は、ffmpeg が先に回転させるので、iw と ih は画面での向きの幅と高さになる
_EVEN_LONG_SIDE = f"trunc(min({{side}},{MAX_SIDE})/2)*2"
SCALE_FILTER = (
    "scale="
    f"w='if(gte(iw,ih),{_EVEN_LONG_SIDE.format(side='iw')},-2)':"
    f"h='if(gte(iw,ih),-2,{_EVEN_LONG_SIDE.format(side='ih')})'"
)


class CompressError(Exception):
    """ffmpeg が動画を圧縮できなかった。"""


def compress_video(source: Path, output: Path, ffmpeg: str) -> None:
    """source の動画（MP4 か QuickTime）を圧縮し、output に MP4 で書き出す。"""
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        # video/mp4 と video/quicktime は、どちらも mov の形式。ほかの形式のファイルは読ませない
        "-f",
        "mov",
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-map",
        "0:a:0?",
        "-vf",
        SCALE_FILTER,
        "-c:v",
        "libopenh264",
        "-b:v",
        VIDEO_BITRATE,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        AUDIO_BITRATE,
        "-ac",
        "2",
        # 撮影日時、場所、タイトルなどのメタデータとチャプターを捨てる
        "-map_metadata",
        "-1",
        "-map_metadata:s:v",
        "-1",
        "-map_metadata:s:a",
        "-1",
        "-map_chapters",
        "-1",
        # ffmpeg の版を書かない
        "-fflags",
        "+bitexact",
        "-movflags",
        "+faststart",
        "-f",
        "mp4",
        str(output),
    ]
    try:
        result = subprocess.run(  # noqa: S603  引数はリストで渡し、シェルを通さない
            command, capture_output=True, check=False, timeout=FFMPEG_TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired as error:
        logger.error("ffmpeg timed out: seconds=%s", FFMPEG_TIMEOUT_SECONDS)
        raise CompressError(f"ffmpeg が {FFMPEG_TIMEOUT_SECONDS} 秒で終わらなかった") from error
    if result.returncode != 0:
        stderr = result.stderr.decode(errors="replace")[:STDERR_LOG_LIMIT]
        logger.error("ffmpeg failed: returncode=%s stderr=%s", result.returncode, stderr)
        raise CompressError(f"ffmpeg が {result.returncode} で終わった：{stderr}")


def main(argv: list[str]) -> int:
    match argv:
        case [source_arg, output_arg]:
            source, output = Path(source_arg), Path(output_arg)
        case _:
            logger.error("使い方: python compress.py <元の動画> <書き出す MP4>")
            return 2
    try:
        compress_video(source, output, os.environ.get("FFMPEG_PATH", "ffmpeg"))
    except CompressError:
        return 1
    logger.info("圧縮した動画を %s に書き出した（%s バイト）", output, output.stat().st_size)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    sys.exit(main(sys.argv[1:]))
