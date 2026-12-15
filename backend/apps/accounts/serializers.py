import unicodedata

from rest_framework import serializers

from apps.accounts.models import DISPLAY_NAME_MAX_LENGTH, User
from apps.rooms.attachments import attachments_enabled


class UserSerializer(serializers.ModelSerializer):
    public_id = serializers.CharField(source="username", read_only=True)

    class Meta:
        model = User
        fields = ("id", "public_id", "display_name")
        read_only_fields = fields


class MeSerializer(serializers.ModelSerializer):
    public_id = serializers.CharField(source="username", read_only=True)
    # 表示名をまだ決めていないときは null
    display_name = serializers.SerializerMethodField()
    # false のとき、メッセージの送信は添付ファイルを受け付けない
    attachments_enabled = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "public_id", "display_name", "attachments_enabled")
        read_only_fields = fields

    def get_display_name(self, user: User) -> str | None:
        return user.display_name or None

    def get_attachments_enabled(self, _user: User) -> bool:
        return attachments_enabled()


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


class LogoutSerializer(serializers.Serializer):
    # ログアウトの後に画面が移る URL
    next_url = serializers.CharField(read_only=True)
