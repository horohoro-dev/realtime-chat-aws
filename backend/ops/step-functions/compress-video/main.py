"""Step Functions が ECS のタスクとして動かし、添付の動画を表示用の MP4 に圧縮して S3 に置く。

元の動画をタスクのディスクに落としてから圧縮し、結果を表示用のキーに置く。
失敗したら 0 以外で終わる。

環境変数
- ATTACHMENTS_BUCKET：添付を置く S3 のバケットの名前
- SOURCE_KEY：元の動画のキー（attachments/<room_id>/<添付の id>）
- DISPLAY_KEY：表示用の動画を置くキー（display/<room_id>/<添付の id>.mp4）
- FFMPEG_PATH：ffmpeg のパス
"""

import functools
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import boto3

import compress

logger = logging.getLogger(__name__)

CONTENT_TYPE = "video/mp4"


@functools.cache
def s3_client() -> Any:
    return boto3.client("s3")


def main() -> None:
    bucket = os.environ["ATTACHMENTS_BUCKET"]
    source_key = os.environ["SOURCE_KEY"]
    display_key = os.environ["DISPLAY_KEY"]
    check_keys(source_key, display_key)
    s3 = s3_client()

    with tempfile.TemporaryDirectory() as work_dir:
        source = Path(work_dir) / "source"
        output = Path(work_dir) / "display.mp4"

        response = s3.get_object(Bucket=bucket, Key=source_key)
        with source.open("wb") as file:
            shutil.copyfileobj(response["Body"], file)
        logger.info("元の動画を落とした：%s バイト", source.stat().st_size)

        compress.compress_video(source, output, os.environ["FFMPEG_PATH"])

        with output.open("rb") as file:
            s3.put_object(Bucket=bucket, Key=display_key, Body=file, ContentType=CONTENT_TYPE)
        logger.info("表示用の動画を置いた：%s バイト", output.stat().st_size)


def check_keys(source_key: str, display_key: str) -> None:
    """元のキーと表示用のキーが、同じルームの同じ添付を指すことを確かめる。"""
    match source_key.split("/"):
        case ["attachments", room_id, attachment_id] if room_id and attachment_id:
            expected = f"display/{room_id}/{attachment_id}.mp4"
        case _:
            raise ValueError(f"元の動画のキーの形が違う：{source_key}")
    if display_key != expected:
        raise ValueError(f"表示用のキーが元のキーと合わない：{display_key}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    main()
