import uuid

from django.conf import settings
from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import LessThanOrEqual

MESSAGE_BODY_MAX_LENGTH = 2000


class Room(models.Model):
    name = models.CharField(max_length=50)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_rooms",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Membership(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = (
            models.UniqueConstraint(fields=["room", "user"], name="unique_membership_room_user"),
        )

    def __str__(self):
        return f"{self.room_id}:{self.user_id}"


class Message(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="messages")
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="sent_messages",
    )
    body = models.TextField(max_length=MESSAGE_BODY_MAX_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = (models.Index(fields=["room", "id"], name="message_room_id_idx"),)
        constraints = (
            models.CheckConstraint(
                condition=LessThanOrEqual(Length("body"), MESSAGE_BODY_MAX_LENGTH),
                name="message_body_max_length",
            ),
        )

    def __str__(self):
        return f"{self.room_id}:{self.id}"


ATTACHMENT_FILENAME_MAX_LENGTH = 255


class AttachmentKind(models.TextChoices):
    IMAGE = "image", "画像"
    VIDEO = "video", "動画"
    PDF = "pdf", "PDF"


class AttachmentStatus(models.TextChoices):
    UPLOADING = "uploading", "アップロード中"
    PROCESSING = "processing", "処理中"
    READY = "ready", "完了"
    INFECTED = "infected", "危険"
    FAILED = "failed", "失敗"


class AttachmentDisplayStatus(models.TextChoices):
    """表示用のファイルの状態。

    画像と動画は画面で見るための小さいファイル、PDF は display/ に写したもの。
    """

    NONE = "none", "なし"
    READY = "ready", "完了"
    FAILED = "failed", "失敗"


class AttachmentScanStatus(models.TextChoices):
    """GuardDuty の S3 のマルウェア検査の結果。値は GuardDuty の scanResultStatus と同じ。"""

    NONE = "", "まだない"
    NO_THREATS_FOUND = "NO_THREATS_FOUND", "脅威なし"
    THREATS_FOUND = "THREATS_FOUND", "脅威あり"
    UNSUPPORTED = "UNSUPPORTED", "検査できない形式"
    ACCESS_DENIED = "ACCESS_DENIED", "読めない"
    FAILED = "FAILED", "検査の失敗"


class Attachment(models.Model):
    # S3 のキーにも使う
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="attachments")
    kind = models.CharField(max_length=10, choices=AttachmentKind.choices)
    content_type = models.CharField(max_length=100)
    size = models.PositiveBigIntegerField()
    # 画面に出すだけで、S3 のキーには使わない
    filename = models.CharField(max_length=ATTACHMENT_FILENAME_MAX_LENGTH)
    status = models.CharField(
        max_length=20, choices=AttachmentStatus.choices, default=AttachmentStatus.UPLOADING
    )
    display_status = models.CharField(
        max_length=10,
        choices=AttachmentDisplayStatus.choices,
        default=AttachmentDisplayStatus.NONE,
    )
    scan_status = models.CharField(
        max_length=20,
        choices=AttachmentScanStatus.choices,
        default=AttachmentScanStatus.NONE,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"{self.message_id}:{self.id}"
