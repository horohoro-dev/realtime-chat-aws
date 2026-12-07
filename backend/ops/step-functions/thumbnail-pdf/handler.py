"""Step Functions から呼ばれ、添付の PDF の1ページ目からサムネイルを作って S3 に置く Lambda。

入力：{"id": "<添付の id>", "kind": "pdf", "key": "attachments/<room_id>/<添付の id>"}
出力：{"id": "<添付の id>", "status": "ready"}

環境変数 ATTACHMENTS_BUCKET に、添付を置く S3 のバケットの名前を渡す。
"""

import functools
import os
from typing import Any

import boto3

import pages
import webp


@functools.cache
def s3_client() -> Any:
    return boto3.client("s3")


def handler(event: dict[str, Any], _context: object) -> dict[str, str]:
    attachment_id = event["id"]
    room_id = room_id_from_key(event["key"], attachment_id)
    bucket = os.environ["ATTACHMENTS_BUCKET"]
    s3 = s3_client()

    data = s3.get_object(Bucket=bucket, Key=event["key"])["Body"].read()
    page = pages.render_first_page(data)

    s3.put_object(
        Bucket=bucket,
        Key=f"thumbnails/{room_id}/{attachment_id}.webp",
        Body=webp.to_thumbnail_webp(page),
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
