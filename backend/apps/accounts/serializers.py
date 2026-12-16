import unicodedata

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts import avatars
from apps.accounts.models import DISPLAY_NAME_MAX_LENGTH, AvatarStatus, User
from apps.rooms.attachments import attachments_enabled

# S3 への署名付き POST の形。boto3 の generate_presigned_post の戻り値
UPLOAD_SCHEMA = {
    "type": "object",
    "description": (
        "S3 への署名付き POST。fields をフォームの項目にし、最後に file を足して url に送る"
    ),
    "properties": {
        "url": {"type": "string", "format": "uri"},
        "fields": {"type": "object", "additionalProperties": {"type": "string"}},
    },
    "required": ["url", "fields"],
}


class UserSerializer(serializers.ModelSerializer):
    public_id = serializers.CharField(source="username", read_only=True)
    # プロフィール画像の S3 の署名付き GET で、1時間で切れる。画像がなければ null
    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "public_id", "display_name", "avatar_url")
        read_only_fields = fields

    def get_avatar_url(self, user: User) -> str | None:
        return avatars.avatar_url(user)


class MeSerializer(serializers.ModelSerializer):
    public_id = serializers.CharField(source="username", read_only=True)
    # 表示名をまだ決めていないときは null
    display_name = serializers.SerializerMethodField()
    # false のとき、メッセージの送信は添付ファイルを受け付けない
    attachments_enabled = serializers.SerializerMethodField()
    # プロフィール画像の S3 の署名付き GET で、1時間で切れる。画像がなければ null
    avatar_url = serializers.SerializerMethodField()
    # false のとき、プロフィール画像を変えられない
    avatar_enabled = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "public_id",
            "display_name",
            "attachments_enabled",
            "avatar_url",
            "avatar_enabled",
        )
        read_only_fields = fields

    def get_display_name(self, user: User) -> str | None:
        return user.display_name or None

    def get_attachments_enabled(self, _user: User) -> bool:
        return attachments_enabled()

    def get_avatar_url(self, user: User) -> str | None:
        return avatars.avatar_url(user)

    def get_avatar_enabled(self, _user: User) -> bool:
        return avatars.avatar_enabled()


class MeUpdateSerializer(serializers.ModelSerializer):
    """前後の空白を除いてから、長さと文字を確かめる。ほかの利用者と同じ表示名でもよい。"""

    display_name = serializers.CharField(max_length=DISPLAY_NAME_MAX_LENGTH)

    class Meta:
        model = User
        fields = ("display_name",)

    def validate_display_name(self, value: str) -> str:
        # 改行とタブも一般カテゴリ Cc に入る
        if any(unicodedata.category(char) == "Cc" for char in value):
            raise serializers.ValidationError("改行や制御文字は使えません。")
        return value


class DisplayNameErrorSerializer(serializers.Serializer):
    display_name = serializers.ListField(child=serializers.CharField(), read_only=True)


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)


class AvatarStartSerializer(serializers.Serializer):
    content_type = serializers.ChoiceField(choices=avatars.CONTENT_TYPES)
    # バイト数
    size = serializers.IntegerField(min_value=1, max_value=avatars.MAX_SIZE)


@extend_schema_field(UPLOAD_SCHEMA)
class UploadField(serializers.DictField):
    pass


class AvatarUploadSerializer(serializers.Serializer):
    # 完了の API に渡す画像の id
    id = serializers.UUIDField(read_only=True)
    upload = UploadField(read_only=True)


class AvatarCompleteSerializer(serializers.Serializer):
    # S3 へのアップロードに成功したか
    uploaded = serializers.BooleanField()


class AvatarCompleteResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AvatarStatus.choices, read_only=True)
    # status が ready のときだけ付く、自分の情報
    me = MeSerializer(required=False)


class LogoutSerializer(serializers.Serializer):
    # ログアウトの後に画面が移る URL
    next_url = serializers.CharField(read_only=True)
