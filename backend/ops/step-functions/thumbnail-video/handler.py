"""Step Functions から呼ばれ、添付の動画の1コマからサムネイルを作って S3 に置く Lambda。

入力：{"id": "<添付の id>", "kind": "video", "key": "attachments/<room_id>/<添付の id>"}
出力：{"id": "<添付の id>", "status": "ready"}

環境変数
- ATTACHMENTS_BUCKET：添付を置く S3 のバケットの名前
- FFMPEG_PATH：ffmpeg のパス
- FFMPEG_CA_FILE：ffmpeg が S3 の証明書を確かめる CA の束。既定は frames.DEFAULT_CA_FILE
"""

import functools
import os
from typing import Any

import boto3

import frames
import webp

# ffmpeg が動画を読み終えるまで使えればよい。ffmpeg の時間の上限より長くする
PRESIGNED_URL_EXPIRES_SECONDS = 300


@functools.cache
def s3_client() -> Any:
    return boto3.client("s3")


def handler(event: dict[str, Any], _context: object) -> dict[str, str]:
    attachment_id = event["id"]
    room_id = room_id_from_key(event["key"], attachment_id)
    bucket = os.environ["ATTACHMENTS_BUCKET"]
    s3 = s3_client()

    url = s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": event["key"]},
        ExpiresIn=PRESIGNED_URL_EXPIRES_SECONDS,
    )
    frame = frames.extract_frame(
        url,
        os.environ["FFMPEG_PATH"],
        os.environ.get("FFMPEG_CA_FILE", frames.DEFAULT_CA_FILE),
    )

    s3.put_object(
        Bucket=bucket,
        Key=f"thumbnails/{room_id}/{attachment_id}.webp",
        Body=webp.to_thumbnail_webp(frame),
        ContentType="image/webp",
    )
    return {"id": attachment_id, "status": "ready"}


def room_id_from_key(key: str, attachment_id: str) -> str:
    """元のファイルのキー（attachments/<room_id>/<添付の id>）から、ルームの id を取り出す。"""
    match key.split("/"):
        case ["attachments", room_id, key_attachment_id] if (
            room_id and key_attachment_id == attachment_id
        ):
            return room_id
        case _:
            raise ValueError(f"添付のキーの形が違う：{key}")
