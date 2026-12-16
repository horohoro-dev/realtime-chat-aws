"""プロフィール画像の決まりと、S3 と Lambda の呼び出し。

settings.ATTACHMENTS_BUCKET と settings.AVATAR_FUNCTION_NAME の両方があるときだけ、
プロフィール画像を変えられる。

S3 のキー（添付ファイルと同じバケット）：
- 元のファイル：avatar-uploads/<利用者の主キー>/<画像の id>。Lambda が処理の最後に消す。
  処理しなかったものは、S3 のライフサイクルが1日で消す
- 作った画像：avatars/<利用者の主キー>/<画像の id>.webp

元のファイルは利用者に渡さないので、元のファイルの署名付き GET の URL は作らない。
"""

import contextlib
import json
import logging
import re
import uuid
from datetime import timedelta
from functools import cache
from typing import Any

import boto3
from botocore.client import BaseClient
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Avatar, AvatarStatus, User
from apps.rooms.attachments import DOWNLOAD_EXPIRES_SECONDS, MB, s3_client
from apps.rooms.models import AttachmentScanStatus

logger = logging.getLogger(__name__)

CONTENT_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp")

MAX_SIZE = 10 * MB

# 1人が START_LIMIT_PERIOD の間に始められる画像の変更の数。DB の Avatar の行の数で数える
START_LIMIT = 10
START_LIMIT_PERIOD = timedelta(hours=1)

UPLOAD_EXPIRES_SECONDS = 15 * 60

# 状態ごとの、この時間を過ぎたら failed とみなす長さ。状態を変えた時刻（updated_at）から測る。
# uploading は署名付き POST の期限と同じ。processing は、Lambda を呼んでいる途中で API のタスクが
# 止まったときにだけ残る
STATUS_TIMEOUTS = {
    AvatarStatus.UPLOADING: timedelta(seconds=UPLOAD_EXPIRES_SECONDS),
    AvatarStatus.SCANNING: timedelta(minutes=5),
    AvatarStatus.PROCESSING: timedelta(minutes=5),
}

UPLOAD_PREFIX = "avatar-uploads/"

_UPLOAD_KEY = re.compile(r"avatar-uploads/(?P<user_id>[0-9]+)/(?P<avatar_id>[0-9a-f-]{36})")

# Lambda の時間の上限は30秒。再試行すると同じ画像を2回処理するので、再試行しない
_LAMBDA_CONFIG = Config(retries={"mode": "standard", "max_attempts": 0}, read_timeout=40)


class AvatarLimitExceededError(Exception):
    """START_LIMIT_PERIOD の間に START_LIMIT 回より多く画像の変更を始めようとした。"""


def avatar_enabled() -> bool:
    return bool(settings.ATTACHMENTS_BUCKET and settings.AVATAR_FUNCTION_NAME)


@cache
def lambda_client() -> BaseClient:
    return boto3.client("lambda", region_name=settings.AWS_REGION, config=_LAMBDA_CONFIG)


def upload_key(avatar: Avatar) -> str:
    return f"{UPLOAD_PREFIX}{avatar.user_id}/{avatar.id}"


def image_key(user_id: int, avatar_id: uuid.UUID) -> str:
    return f"avatars/{user_id}/{avatar_id}.webp"


def avatar_url(user: User) -> str | None:
    """今の画像の署名付き GET の URL。画像がなければ None。"""
    if user.avatar_id is None or not settings.ATTACHMENTS_BUCKET:
        return None
    return s3_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.ATTACHMENTS_BUCKET, "Key": image_key(user.pk, user.avatar_id)},
        ExpiresIn=DOWNLOAD_EXPIRES_SECONDS,
    )


def start(user: User, content_type: str, size: int) -> tuple[Avatar, dict[str, Any]]:
    """uploading の Avatar を作り、元のファイルを上げる署名付き POST と一緒に返す。

    回数の上限を超えるときは AvatarLimitExceededError を送出する。
    """
    with transaction.atomic():
        # 同じ利用者の開始が同時に来ても上限を超えないよう、利用者の行をロックしてから数える
        User.objects.select_for_update().filter(pk=user.pk).first()
        recent = Avatar.objects.filter(
            user=user, created_at__gt=timezone.now() - START_LIMIT_PERIOD
        ).count()
        if recent >= START_LIMIT:
            raise AvatarLimitExceededError
        avatar = Avatar.objects.create(user=user, content_type=content_type, size=size)
    upload = s3_client().generate_presigned_post(
        Bucket=settings.ATTACHMENTS_BUCKET,
        Key=upload_key(avatar),
        Fields={"Content-Type": content_type},
        Conditions=[
            {"Content-Type": content_type},
            ["content-length-range", 1, MAX_SIZE],
        ],
        ExpiresIn=UPLOAD_EXPIRES_SECONDS,
    )
    return avatar, upload


def _set_status(avatar: Avatar, status: str) -> None:
    avatar.status = status
    avatar.save(update_fields=["status", "updated_at"])


def _uploaded_object_matches(avatar: Avatar) -> bool:
    """S3 に元のファイルがあり、大きさが開始のときと同じかを確かめる。

    バケットのポリシーが、マルウェアの検査を通る前の元のファイルの GetObject と HeadObject を
    拒むので、ListObjectsV2 で確かめる。
    Content-Type は、署名付き POST の条件で開始のときと同じに限っている。
    """
    key = upload_key(avatar)
    try:
        listed = s3_client().list_objects_v2(
            Bucket=settings.ATTACHMENTS_BUCKET, Prefix=key, MaxKeys=1
        )
    except ClientError as error:
        logger.warning(
            "プロフィール画像を S3 で確かめられませんでした: id=%s code=%s",
            avatar.id,
            error.response.get("Error", {}).get("Code"),
        )
        return False
    found = next((obj for obj in listed.get("Contents", []) if obj["Key"] == key), None)
    if found is None:
        logger.warning("S3 にプロフィール画像がありません: id=%s", avatar.id)
        return False
    if found["Size"] != avatar.size:
        logger.warning(
            "S3 のプロフィール画像の大きさが開始のときと違います: id=%s size=%s",
            avatar.id,
            found["Size"],
        )
        return False
    return True


def advance(avatar: Avatar, *, uploaded: bool) -> bool:
    """行をロックした avatar を、状態に従って進める。processing にしたときだけ True を返す。

    True を返したら、呼び出し側はコミットしてロックを外してから process を呼ぶ。
    ほかの呼び出しは processing を見て何もしないので、Lambda を呼ぶのは1回だけになる。
    """
    timeout = STATUS_TIMEOUTS.get(avatar.status)
    if timeout is not None and timezone.now() - avatar.updated_at > timeout:
        logger.info("時間切れのプロフィール画像を failed にします: id=%s", avatar.id)
        _set_status(avatar, AvatarStatus.FAILED)
    if avatar.status == AvatarStatus.UPLOADING:
        matches = uploaded and _uploaded_object_matches(avatar)
        _set_status(avatar, AvatarStatus.SCANNING if matches else AvatarStatus.FAILED)
    if avatar.status != AvatarStatus.SCANNING or not avatar.scan_status:
        return False
    if avatar.scan_status == AttachmentScanStatus.NO_THREATS_FOUND:
        _set_status(avatar, AvatarStatus.PROCESSING)
        return True
    if avatar.scan_status == AttachmentScanStatus.THREATS_FOUND:
        _set_status(avatar, AvatarStatus.INFECTED)
    else:
        _set_status(avatar, AvatarStatus.FAILED)
    return False


def _invoke(avatar: Avatar) -> bool:
    """Lambda で画像を作り、作れたかを返す。"""
    try:
        response = lambda_client().invoke(
            FunctionName=settings.AVATAR_FUNCTION_NAME,
            InvocationType="RequestResponse",
            Payload=json.dumps({"key": upload_key(avatar)}).encode(),
        )
        payload = response["Payload"].read()
    except (BotoCoreError, ClientError):
        logger.exception("プロフィール画像の Lambda を呼べませんでした: id=%s", avatar.id)
        return False
    if response.get("FunctionError"):
        logger.warning(
            "プロフィール画像の Lambda が失敗しました: id=%s error=%s payload=%s",
            avatar.id,
            response["FunctionError"],
            payload[:1000],
        )
        return False
    expected = image_key(avatar.user_id, avatar.id)
    try:
        key = json.loads(payload).get("key")
    except (ValueError, AttributeError):
        key = None
    if key != expected:
        logger.warning(
            "プロフィール画像の Lambda の出力が違います: id=%s payload=%s",
            avatar.id,
            payload[:1000],
        )
        return False
    return True


def process(avatar: Avatar) -> None:
    """processing の avatar を Lambda で処理し、ready か failed にする。DB のロックを持たずに呼ぶ。

    ready にしたら、利用者の今の画像より新しく始めたものだけを利用者の画像にし、古い画像を消す。
    利用者の画像にしなかった avatar の作った画像は消す。Lambda が画像を書いた後に失敗や時間切れに
    なることがあるので、failed にしたときも消す。
    """
    if not _invoke(avatar):
        Avatar.objects.filter(pk=avatar.pk, status=AvatarStatus.PROCESSING).update(
            status=AvatarStatus.FAILED, updated_at=timezone.now()
        )
        avatar.refresh_from_db()
        delete_image(avatar.user_id, avatar.id)
        return
    with transaction.atomic():
        # 画像の差し替えと外す操作が同時に来ても、古い画像を取り違えないよう、利用者の行をロックする
        user = User.objects.select_for_update().get(pk=avatar.user_id)
        changed = Avatar.objects.filter(pk=avatar.pk, status=AvatarStatus.PROCESSING).update(
            status=AvatarStatus.READY, updated_at=timezone.now()
        )
        current = user.avatar
        if not changed:
            logger.warning(
                "処理の間に processing でなくなったプロフィール画像です: id=%s", avatar.id
            )
            unused_avatar_id = avatar.id
        elif current is not None and current.created_at > avatar.created_at:
            logger.info(
                "後から始めた画像がすでに使われているので、この画像は使いません: id=%s current=%s",
                avatar.id,
                current.id,
            )
            unused_avatar_id = avatar.id
        else:
            unused_avatar_id = user.avatar_id
            user.avatar_id = avatar.pk
            user.save(update_fields=["avatar"])
    avatar.refresh_from_db()
    if unused_avatar_id is not None:
        delete_image(avatar.user_id, unused_avatar_id)


def remove(user: User) -> None:
    """利用者の画像を外し、画像を消す。

    終わっていない画像の変更も failed にし、外した後に完了の API が新しい画像を付けないようにする。
    """
    with transaction.atomic():
        locked = User.objects.select_for_update().get(pk=user.pk)
        Avatar.objects.filter(
            user=locked,
            status__in=[AvatarStatus.UPLOADING, AvatarStatus.SCANNING, AvatarStatus.PROCESSING],
        ).update(status=AvatarStatus.FAILED, updated_at=timezone.now())
        old_avatar_id = locked.avatar_id
        if old_avatar_id is not None:
            locked.avatar = None
            locked.save(update_fields=["avatar"])
    if old_avatar_id is not None:
        delete_image(user.pk, old_avatar_id)


def delete_image(user_id: int, avatar_id: uuid.UUID) -> None:
    """作った画像を S3 から消す。消せなければログに残し、画像は S3 に残す。"""
    if not settings.ATTACHMENTS_BUCKET:
        return
    try:
        s3_client().delete_object(
            Bucket=settings.ATTACHMENTS_BUCKET, Key=image_key(user_id, avatar_id)
        )
    except (BotoCoreError, ClientError):
        logger.exception(
            "古いプロフィール画像を消せませんでした: user_id=%s id=%s", user_id, avatar_id
        )


def is_upload_key(key: str) -> bool:
    return key.startswith(UPLOAD_PREFIX)


def record_scan_result(key: str, scan_status: str) -> None:
    """元のファイルのキー（avatar-uploads/<利用者の主キー>/<画像の id>）の Avatar に、
    検査の結果を記録する。

    記録するのは、uploading と scanning の Avatar のうち、検査の結果がまだないものだけ。
    処理は始めない。完了の API が始める。
    """
    match = _UPLOAD_KEY.fullmatch(key)
    found = Avatar.objects.none()
    if match is not None:
        with contextlib.suppress(ValueError):
            found = Avatar.objects.filter(
                pk=uuid.UUID(match["avatar_id"]), user_id=match["user_id"]
            )
    with transaction.atomic():
        avatar = found.select_for_update().first()
        if avatar is None:
            logger.warning("キーに当たるプロフィール画像がありません: key=%s", key)
            return
        if avatar.scan_status:
            logger.info(
                "検査の結果はすでにあります: id=%s scan_status=%s received=%s",
                avatar.id,
                avatar.scan_status,
                scan_status,
            )
            return
        if avatar.status not in {AvatarStatus.UPLOADING, AvatarStatus.SCANNING}:
            logger.info(
                "検査の結果を記録しない状態のプロフィール画像です: id=%s status=%s",
                avatar.id,
                avatar.status,
            )
            return
        avatar.scan_status = scan_status
        avatar.save(update_fields=["scan_status"])
