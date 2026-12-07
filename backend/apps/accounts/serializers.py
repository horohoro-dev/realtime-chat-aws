from rest_framework import serializers

from apps.accounts.models import User
from apps.rooms.attachments import attachments_enabled


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username")
        read_only_fields = fields


class MeSerializer(serializers.ModelSerializer):
    # 利用者名をまだ決めていないときは null
    username = serializers.SerializerMethodField()
    # false のとき、メッセージの送信は添付ファイルを受け付けない
    attachments_enabled = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "attachments_enabled")
        read_only_fields = fields

    def get_username(self, user: User) -> str | None:
        return user.username if user.username_chosen else None

    def get_attachments_enabled(self, _user: User) -> bool:
        return attachments_enabled()


class UsernameSerializer(serializers.ModelSerializer):
    """使える文字、長さ、重複の検査は、User.username のフィールドの決まりに従う。"""

    class Meta:
        model = User
        fields = ("username",)


class UsernameErrorSerializer(serializers.Serializer):
    username = serializers.ListField(child=serializers.CharField(), read_only=True)


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True)


class LogoutSerializer(serializers.Serializer):
    # ログアウトの後に画面が移る URL
    next_url = serializers.CharField(read_only=True)
