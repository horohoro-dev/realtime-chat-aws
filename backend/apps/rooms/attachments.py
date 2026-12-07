"""添付ファイルの決まりと、S3 と Step Functions の呼び出し。

settings.ATTACHMENTS_BUCKET と settings.ATTACHMENTS_STATE_MACHINE_ARN の両方があるときだけ、
添付ファイルを受け付ける。

S3 のキー：
- 元のファイル：attachments/<room_id>/<attachment_id>
- サムネイル：thumbnails/<room_id>/<attachment_id>.webp
- 表示用：display/<room_id>/<attachment_id>.webp（画像）、
  display/<room_id>/<attachment_id>.mp4（動画）、display/<room_id>/<attachment_id>.pdf（PDF の写し）

元のファイルは利用者に渡さないので、元のファイルの署名付き GET の URL は作らない。
"""

import json
import logging
from datetime import datetime, timedelta
from functools import cache
from typing import Any
from urllib.parse import quote

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.rooms.models import (
    Attachment,
    AttachmentDisplayStatus,
    AttachmentKind,
    AttachmentStatus,
    Message,
)

logger = logging.getLogger(__name__)

MB = 1024 * 1024

# Content-Type ごとの、添付の種類と大きさの上限（バイト）
CONTENT_TYPE_RULES: dict[str, tuple[str, int]] = {
    "image/jpeg": (AttachmentKind.IMAGE, 10 * MB),
    "image/png": (AttachmentKind.IMAGE, 10 * MB),
    "image/gif": (AttachmentKind.IMAGE, 10 * MB),
    "image/webp": (AttachmentKind.IMAGE, 10 * MB),
    "video/mp4": (AttachmentKind.VIDEO, 100 * MB),
    "video/quicktime": (AttachmentKind.VIDEO, 100 * MB),
    "application/pdf": (AttachmentKind.PDF, 20 * MB),
}

MAX_ATTACHMENTS_PER_MESSAGE = 4

# 100 MB の動画を遅い回線でも送り終えられる長さにする
UPLOAD_EXPIRES_SECONDS = 15 * 60

# 画面は WebSocket を1時間で張り直し、そのときに一覧を取り直して URL も新しくする
DOWNLOAD_EXPIRES_SECONDS = 60 * 60

# S3 のライフサイクルが、作ってから90日でオブジェクトを消す
RETENTION_PERIOD = timedelta(days=90)

# この時間を過ぎても uploading の添付は、完了の API が呼ばれなかった（送信が途中で止まった）とみなす
UPLOAD_TIMEOUT = timedelta(hours=1)

# processing になってからこの時間を過ぎても processing の添付は、処理の結果が届かなかったとみなす。
# API を止める夜間に処理が終わると、結果を送る Lambda が API に届かずに失敗する。
# processing になった時刻は持たないので、送信から UPLOAD_TIMEOUT と合わせた長さで判定する
PROCESSING_TIMEOUT = timedelta(hours=1)

EXPIRED_STATUS = "expired"

_DISPLAY_EXTENSIONS = {
    AttachmentKind.IMAGE: "webp",
    AttachmentKind.VIDEO: "mp4",
    AttachmentKind.PDF: "pdf",
}

# 出せる添付（status と display_status がどちらも ready）を選ぶ、Attachment の問い合わせの条件。
# 保存期間を過ぎた添付も DB の値は変えないので、出せる添付だった expired もこの条件に入る
VISIBLE_ATTACHMENT = Q(status=AttachmentStatus.READY, display_status=AttachmentDisplayStatus.READY)

# 署名付きの URL を SigV4 で、リージョンのエンドポイント
# （<バケット>.s3.<リージョン>.amazonaws.com）に作る。ブラウザは、この URL に直接 POST する
_CLIENT_CONFIG = Config(signature_version="s3v4", s3={"addressing_style": "virtual"})


def attachments_enabled() -> bool:
    return bool(settings.ATTACHMENTS_BUCKET and settings.ATTACHMENTS_STATE_MACHINE_ARN)


def kind_for(content_type: str) -> str:
    return CONTENT_TYPE_RULES[content_type][0]


def max_size_for(content_type: str) -> int:
    return CONTENT_TYPE_RULES[content_type][1]


@cache
def s3_client() -> BaseClient:
    return boto3.client("s3", region_name=settings.AWS_REGION, config=_CLIENT_CONFIG)


@cache
def stepfunctions_client() -> BaseClient:
    return boto3.client("stepfunctions", region_name=settings.AWS_REGION)


def original_key(attachment: Attachment) -> str:
    return f"attachments/{attachment.message.room_id}/{attachment.id}"


def thumbnail_key(attachment: Attachment) -> str:
    return f"thumbnails/{attachment.message.room_id}/{attachment.id}.webp"


def display_key(attachment: Attachment) -> str:
    extension = _DISPLAY_EXTENSIONS[attachment.kind]
    return f"display/{attachment.message.room_id}/{attachment.id}.{extension}"


def download_filename(attachment: Attachment) -> str:
    """保存するときのファイル名。画像と動画は、拡張子を表示用のファイルの形式に付け替える。"""
    if attachment.kind == AttachmentKind.PDF:
        return attachment.filename
    stem, dot, _ = attachment.filename.rpartition(".")
    base = stem if dot and stem else attachment.filename
    return f"{base}.{_DISPLAY_EXTENSIONS[attachment.kind]}"


def is_visible(attachment: Attachment) -> bool:
    """出せる添付か、出せる添付だった expired か。"""
    return (
        attachment.status == AttachmentStatus.READY
        and attachment.display_status == AttachmentDisplayStatus.READY
    )


def public_status(attachment: Attachment, now: datetime | None = None) -> str:
    """API が返す状態。DB の status に、保存期間と、送信か処理が途中で止まった場合を反映する。"""
    age = (now or timezone.now()) - attachment.created_at
    if age > RETENTION_PERIOD:
        return EXPIRED_STATUS
    if attachment.status == AttachmentStatus.UPLOADING and age > UPLOAD_TIMEOUT:
        return AttachmentStatus.FAILED
    if (
        attachment.status == AttachmentStatus.PROCESSING
        and age > UPLOAD_TIMEOUT + PROCESSING_TIMEOUT
    ):
        return AttachmentStatus.FAILED
    return attachment.status


def public_display_status(attachment: Attachment, now: datetime | None = None) -> str:
    """API が返す表示用のファイルの状態。

    動画の圧縮の結果は、API を止める夜間には届かない。送信から UPLOAD_TIMEOUT と
    PROCESSING_TIMEOUT を足した時間を過ぎても none の動画は、圧縮できなかったとみなす。
    """
    if (
        attachment.kind == AttachmentKind.VIDEO
        and attachment.status == AttachmentStatus.READY
        and attachment.display_status == AttachmentDisplayStatus.NONE
        and (now or timezone.now()) - attachment.created_at > UPLOAD_TIMEOUT + PROCESSING_TIMEOUT
    ):
        return AttachmentDisplayStatus.FAILED
    return attachment.display_status


def presigned_post(attachment: Attachment) -> dict[str, Any]:
    """ブラウザが S3 に元のファイルを直接上げるための、署名付き POST の URL とフォームの項目。"""
    return s3_client().generate_presigned_post(
        Bucket=settings.ATTACHMENTS_BUCKET,
        Key=original_key(attachment),
        Fields={"Content-Type": attachment.content_type},
        Conditions=[
            {"Content-Type": attachment.content_type},
            ["content-length-range", 1, max_size_for(attachment.content_type)],
        ],
        ExpiresIn=UPLOAD_EXPIRES_SECONDS,
    )


def presigned_get(key: str, *, download_filename: str | None = None) -> str | None:
    """S3 のオブジェクトの署名付き GET の URL。download_filename を渡すと、ブラウザに保存させる。"""
    if not attachments_enabled():
        return None
    params = {"Bucket": settings.ATTACHMENTS_BUCKET, "Key": key}
    if download_filename is not None:
        params["ResponseContentDisposition"] = (
            f"attachment; filename*=UTF-8''{quote(download_filename, safe='')}"
        )
    return s3_client().generate_presigned_url(
        "get_object", Params=params, ExpiresIn=DOWNLOAD_EXPIRES_SECONDS
    )


def _uploaded_object_matches(attachment: Attachment) -> bool:
    """S3 に元のファイルがあり、大きさが送信のときと同じかを確かめる。

    バケットのポリシーが、マルウェアの検査を通る前の元のファイルの GetObject を拒む。
    HeadObject も同じ権限で拒まれるので、ListObjectsV2 で確かめる。
    Content-Type は、署名付き POST の条件で送信のときと同じに限っている。
    """
    key = original_key(attachment)
    try:
        listed = s3_client().list_objects_v2(
            Bucket=settings.ATTACHMENTS_BUCKET, Prefix=key, MaxKeys=1
        )
    except ClientError as error:
        logger.warning(
            "添付ファイルを S3 で確かめられませんでした: id=%s code=%s",
            attachment.id,
            error.response.get("Error", {}).get("Code"),
        )
        return False
    found = next((obj for obj in listed.get("Contents", []) if obj["Key"] == key), None)
    if found is None:
        logger.warning("S3 に添付ファイルがありません: id=%s", attachment.id)
        return False
    if found["Size"] != attachment.size:
        logger.warning(
            "S3 の添付ファイルの大きさが送信のときと違います: id=%s size=%s",
            attachment.id,
            found["Size"],
        )
        return False
    return True


def complete_uploads(message: Message, uploaded: set, failed: set) -> tuple[bool, list[Attachment]]:
    """uploading の添付を、アップロードの成否から processing か failed にする。

    uploading でない添付と、送信の途中で止まったとみなす添付は変えない。
    返す値は、この呼び出しで変わった添付があったかと、処理を始める添付。
    Step Functions の実行はメッセージごとに1回なので、この呼び出しで変わった添付があり、
    uploading の添付が残っていないときだけ、メッセージの processing の添付をすべて返す。
    それ以外は空を返す。
    """
    pending = list(
        message.attachments.select_for_update().filter(
            status=AttachmentStatus.UPLOADING,
            created_at__gt=timezone.now() - UPLOAD_TIMEOUT,
        )
    )
    changed = False
    for attachment in pending:
        if attachment.id in failed:
            attachment.status = AttachmentStatus.FAILED
        elif attachment.id in uploaded:
            attachment.status = (
                AttachmentStatus.PROCESSING
                if _uploaded_object_matches(attachment)
                else AttachmentStatus.FAILED
            )
        else:
            continue
        attachment.save(update_fields=["status"])
        changed = True
    if not changed or any(a.status == AttachmentStatus.UPLOADING for a in pending):
        return changed, []
    return changed, list(message.attachments.filter(status=AttachmentStatus.PROCESSING))


def start_processing(message: Message, attachments: list[Attachment]) -> None:
    """Step Functions の実行を始める。始められなければ、渡した添付を failed にする。

    実行の名前はメッセージの id にする。同じ名前の実行は、ステートマシンが2回目を拒む。
    """
    payload = {
        "message_id": message.id,
        "attachments": [
            {"id": str(attachment.id), "kind": attachment.kind, "key": original_key(attachment)}
            for attachment in attachments
        ],
    }
    try:
        stepfunctions_client().start_execution(
            stateMachineArn=settings.ATTACHMENTS_STATE_MACHINE_ARN,
            name=str(message.id),
            input=json.dumps(payload),
        )
    except (BotoCoreError, ClientError):
        logger.exception("添付ファイルの処理を始められませんでした: message_id=%s", message.id)
        Attachment.objects.filter(
            id__in=[attachment.id for attachment in attachments],
            status=AttachmentStatus.PROCESSING,
        ).update(status=AttachmentStatus.FAILED)


def apply_results(message: Message, results: list[dict[str, Any]]) -> bool:
    """処理の結果を添付に反映し、変わった添付があったかを返す。

    status は processing から ready、infected、failed にだけ、display_status は
    status が ready の添付の none から ready か failed にだけ変える。
    それ以外の変化と、すでに同じ値のものは何もしない。結果を送る Lambda の再試行で
    同じ結果が2回届くことと、動画の2つの結果の順番が入れ替わることがある。
    メッセージにない添付の結果は、ログに残して捨てる。
    """
    by_id = {
        attachment.id: attachment
        for attachment in message.attachments.select_for_update().filter(
            id__in=[result["id"] for result in results]
        )
    }
    changed = False
    for result in results:
        attachment = by_id.get(result["id"])
        if attachment is None:
            logger.warning(
                "メッセージにない添付の結果を受けました: message_id=%s id=%s",
                message.id,
                result["id"],
            )
            continue
        fields = []
        new_status = result.get("status")
        if new_status is not None and attachment.status == AttachmentStatus.PROCESSING:
            attachment.status = new_status
            fields.append("status")
        new_display_status = result.get("display_status")
        if (
            new_display_status is not None
            and attachment.status == AttachmentStatus.READY
            and attachment.display_status == AttachmentDisplayStatus.NONE
        ):
            attachment.display_status = new_display_status
            fields.append("display_status")
        if fields:
            attachment.save(update_fields=fields)
            changed = True
    return changed
