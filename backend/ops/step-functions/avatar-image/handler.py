"""プロフィール画像の元のファイルを S3 から読み、256 px 四方の WebP にして S3 に置く Lambda。

入力：{"key": "avatar-uploads/<利用者の主キー>/<画像の id>"}
出力：{"key": "avatars/<利用者の主キー>/<画像の id>.webp"}

成功しても失敗しても、最後に元のファイルを消す。
環境変数 ATTACHMENTS_BUCKET に、ファイルを置く S3 のバケットの名前を渡す。
"""

import functools
import logging
import os
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

import images

WEBP_CONTENT_TYPE = "image/webp"

logger = logging.getLogger(__name__)


@functools.cache
def s3_client() -> Any:
    return boto3.client("s3")


def handler(event: dict[str, Any], _context: object) -> dict[str, str]:
    source_key = event["key"]
    user_id, avatar_id = ids_from_key(source_key)
    bucket = os.environ["ATTACHMENTS_BUCKET"]
    s3 = s3_client()
    avatar_key = f"avatars/{user_id}/{avatar_id}.webp"

    try:
        data = s3.get_object(Bucket=bucket, Key=source_key)["Body"].read()
        s3.put_object(
            Bucket=bucket,
            Key=avatar_key,
            Body=images.convert(data),
            ContentType=WEBP_CONTENT_TYPE,
        )
    finally:
        # 消せなくても、処理の結果（戻り値か例外）を隠さない。
        # 残った元のファイルはバケットのライフサイクルで消える
        try:
            s3.delete_object(Bucket=bucket, Key=source_key)
        except (BotoCoreError, ClientError):
            logger.exception("元のファイルを消せなかった：%s", source_key)
    return {"key": avatar_key}


def ids_from_key(key: str) -> tuple[str, str]:
    """元のファイルのキー（avatar-uploads/<利用者の主キー>/<画像の id>）から、2つを取り出す。"""
    match key.split("/"):
        case ["avatar-uploads", user_id, avatar_id] if user_id and avatar_id:
            return user_id, avatar_id
        case _:
            raise ValueError(f"プロフィール画像のキーの形が違う：{key}")
