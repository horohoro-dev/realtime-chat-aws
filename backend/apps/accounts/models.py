import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.rooms.models import AttachmentScanStatus

DISPLAY_NAME_MAX_LENGTH = 30


class User(AbstractUser):
    """username には利用者の ID が入る。API では public_id という名前で返す。"""

    # Cognito の利用者の ID（ID トークンの sub）。Cognito を使わずに作った利用者は空
    cognito_sub = models.CharField(max_length=255, unique=True, null=True, blank=True)
    # 画面に出す名前。ほかの利用者と同じでもよい。空の間は表示名をまだ決めていない。
    # db_default は、この列を知らない版のタスクが利用者を作るときに使われる
    display_name = models.CharField(
        max_length=DISPLAY_NAME_MAX_LENGTH, blank=True, default="", db_default=""
    )
    # アプリは使わない。デプロイはマイグレーションの後にタスクを入れ替えるので、
    # 入れ替え前のタスクと戻し先のタスク定義がこの列を読む。
    # 列を消すのは、この列を読まない版だけが動くようになってから
    username_chosen = models.BooleanField(default=True)
    # 今出しているプロフィール画像。ready の Avatar だけを指す
    avatar = models.ForeignKey(
        "Avatar", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )


class AvatarStatus(models.TextChoices):
    UPLOADING = "uploading", "アップロード中"
    SCANNING = "scanning", "検査中"
    PROCESSING = "processing", "処理中"
    READY = "ready", "完了"
    INFECTED = "infected", "危険"
    FAILED = "failed", "失敗"


class Avatar(models.Model):
    """プロフィール画像の変更の1回分。id は S3 のキーにも使う。"""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="avatars"
    )
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    status = models.CharField(
        max_length=20, choices=AvatarStatus.choices, default=AvatarStatus.UPLOADING
    )
    scan_status = models.CharField(
        max_length=20,
        choices=AttachmentScanStatus.choices,
        default=AttachmentScanStatus.NONE,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    # 状態を変えた時刻。状態ごとの時間切れの判定に使う
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = (models.Index(fields=("user", "created_at")),)

    def __str__(self):
        return str(self.id)
