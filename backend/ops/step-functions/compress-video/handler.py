"""Step Functions から呼ばれ、添付の動画の表示用の MP4 とサムネイルを S3 に置く Lambda。

元の動画を /tmp に落とし、そのファイルから1コマを切り出してサムネイルを作り、
表示用の MP4 に圧縮する。
どちらも作れたときだけ S3 に置く。

入力：{"id": "<添付の id>", "kind": "video", "key": "attachments/<room_id>/<添付の id>"}
出力：{"id": "<添付の id>", "status": "ready", "display_status": "ready"}

環境変数
- ATTACHMENTS_BUCKET：添付を置く S3 のバケットの名前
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
import frames
import webp

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

VIDEO_CONTENT_TYPE = "video/mp4"
WEBP_CONTENT_TYPE = "image/webp"


class UnreadableFileError(Exception):
    """中身を、添付の種類のファイルとして読めない。

    ffmpeg が、動画からコマを切り出せないか、動画を圧縮できなかった。
    Step Functions は、Lambda の例外のクラスの名前をエラーの名前として受ける。
    このエラーは再試行しても結果が変わらないので、再試行の対象にしない。
    S3 の読み書きの失敗は、botocore の例外のまま投げる。
    """


@functools.cache
def s3_client() -> Any:
    return boto3.client("s3")


def handler(event: dict[str, Any], _context: object) -> dict[str, str]:
    attachment_id = event["id"]
    room_id = room_id_from_key(event["key"], attachment_id)
    bucket = os.environ["ATTACHMENTS_BUCKET"]
    ffmpeg = os.environ["FFMPEG_PATH"]
    s3 = s3_client()

    with tempfile.TemporaryDirectory() as work_dir:
        source = Path(work_dir) / "source"
        display = Path(work_dir) / "display.mp4"

        response = s3.get_object(Bucket=bucket, Key=event["key"])
        with source.open("wb") as file:
            shutil.copyfileobj(response["Body"], file)
        logger.info("元の動画を落とした：%s バイト", source.stat().st_size)

        try:
            thumbnail = webp.to_thumbnail_webp(frames.extract_frame(source, ffmpeg))
            compress.compress_video(source, display, ffmpeg)
        except (frames.FrameError, compress.CompressError) as error:
            raise UnreadableFileError("動画として読めない") from error

        with display.open("rb") as file:
            s3.put_object(
                Bucket=bucket,
                Key=f"display/{room_id}/{attachment_id}.mp4",
                Body=file,
                ContentType=VIDEO_CONTENT_TYPE,
            )
        logger.info("表示用の動画を置いた：%s バイト", display.stat().st_size)

    s3.put_object(
        Bucket=bucket,
        Key=f"thumbnails/{room_id}/{attachment_id}.webp",
        Body=thumbnail,
        ContentType=WEBP_CONTENT_TYPE,
    )
    return {"id": attachment_id, "status": "ready", "display_status": "ready"}


def room_id_from_key(key: str, attachment_id: str) -> str:
    """元のファイルのキー（attachments/<room_id>/<添付の id>）から、ルームの id を取り出す。"""
    match key.split("/"):
        case ["attachments", room_id, key_attachment_id] if (
            room_id and key_attachment_id == attachment_id
        ):
            return room_id
        case _:
            raise ValueError(f"添付のキーの形が違う：{key}")
