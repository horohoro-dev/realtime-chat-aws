from typing import Any, ClassVar

from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema_field, extend_schema_serializer
from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.serializers import UserSerializer
from apps.rooms import attachments
from apps.rooms.models import (
    ATTACHMENT_FILENAME_MAX_LENGTH,
    Attachment,
    AttachmentDisplayStatus,
    AttachmentKind,
    AttachmentScanStatus,
    AttachmentStatus,
    Membership,
    Message,
    Room,
)


class RoomSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)

    class Meta:
        model = Room
        fields = ("id", "name", "created_by", "created_at")
        read_only_fields = ("id", "created_by", "created_at")


class MemberSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    # 招待する利用者の ID。前後の空白は除き、大文字と小文字は区別する
    public_id = serializers.CharField(write_only=True)

    class Meta:
        model = Membership
        fields = ("user", "joined_at", "public_id")
        read_only_fields = ("user", "joined_at")

    def validate(self, attrs):
        public_id = attrs.pop("public_id")
        # 無効にされた利用者と、表示名を決めていない利用者はルームを使えないので、
        # いない利用者と同じに扱う
        user = (
            User.objects.filter(username=public_id, is_active=True).exclude(display_name="").first()
        )
        if user is None:
            raise serializers.ValidationError({"public_id": ["このIDの利用者はいません。"]})
        if Membership.objects.filter(room=self.context["room"], user=user).exists():
            raise serializers.ValidationError({"public_id": ["すでにこのルームのメンバーです。"]})
        attrs["user"] = user
        return attrs

    def create(self, validated_data):
        try:
            with transaction.atomic():
                return Membership.objects.create(
                    room=self.context["room"], user=validated_data["user"]
                )
        except IntegrityError as error:
            raise serializers.ValidationError(
                {"public_id": ["すでにこのルームのメンバーです。"]}
            ) from error


PUBLIC_ATTACHMENT_STATUS_CHOICES = (
    *AttachmentStatus.choices,
    (attachments.EXPIRED_STATUS, "保存期間を過ぎた"),
)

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


class AttachmentSerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()
    display_status = serializers.SerializerMethodField()
    # 3つの URL は S3 の署名付き GET で、1時間で切れる。出せる添付にだけ付ける
    thumbnail_url = serializers.SerializerMethodField()
    display_url = serializers.SerializerMethodField()
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = Attachment
        fields = (
            "id",
            "kind",
            "filename",
            "size",
            "status",
            "display_status",
            "thumbnail_url",
            "display_url",
            "file_url",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=PUBLIC_ATTACHMENT_STATUS_CHOICES))
    def get_status(self, attachment: Attachment) -> str:
        return attachments.public_status(attachment)

    @extend_schema_field(serializers.ChoiceField(choices=AttachmentDisplayStatus.choices))
    def get_display_status(self, attachment: Attachment) -> str:
        return attachments.public_display_status(attachment)

    def _has_urls(self, attachment: Attachment) -> bool:
        return attachments.is_visible(attachment) and (
            attachments.public_status(attachment) == AttachmentStatus.READY
        )

    def get_thumbnail_url(self, attachment: Attachment) -> str | None:
        if not self._has_urls(attachment):
            return None
        return attachments.presigned_get(attachments.thumbnail_key(attachment))

    def get_display_url(self, attachment: Attachment) -> str | None:
        """画像と動画の表示用のファイル。PDF には付けない。"""
        if attachment.kind == AttachmentKind.PDF or not self._has_urls(attachment):
            return None
        return attachments.presigned_get(attachments.display_key(attachment))

    def get_file_url(self, attachment: Attachment) -> str | None:
        """表示用のファイル（PDF は表示用の置き場所の写し）を、ブラウザで開かずに保存させる URL。"""
        if not self._has_urls(attachment):
            return None
        return attachments.presigned_get(
            attachments.display_key(attachment),
            download_filename=attachments.download_filename(attachment),
        )


class UploadingAttachmentSerializer(AttachmentSerializer):
    upload = serializers.SerializerMethodField()

    class Meta(AttachmentSerializer.Meta):
        fields = (*AttachmentSerializer.Meta.fields, "upload")
        read_only_fields = fields

    @extend_schema_field(UPLOAD_SCHEMA)
    def get_upload(self, attachment: Attachment) -> dict[str, Any]:
        return attachments.presigned_post(attachment)


class MessageSerializer(serializers.ModelSerializer):
    sender = UserSerializer(read_only=True)
    attachments = AttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = Message
        fields = ("id", "sender", "body", "attachments", "created_at")
        read_only_fields = ("id", "sender", "attachments", "created_at")


class CreatedMessageSerializer(MessageSerializer):
    """送った本人に返すメッセージ。添付ごとに、S3 へのアップロードの署名付き POST を付ける。"""

    attachments = UploadingAttachmentSerializer(many=True, read_only=True)


class NewAttachmentSerializer(serializers.Serializer):
    filename = serializers.CharField(max_length=ATTACHMENT_FILENAME_MAX_LENGTH)
    content_type = serializers.ChoiceField(choices=list(attachments.CONTENT_TYPE_RULES))
    size = serializers.IntegerField(min_value=1, help_text="バイト数")

    def validate(self, attrs):
        max_size = attachments.max_size_for(attrs["content_type"])
        if attrs["size"] > max_size:
            raise serializers.ValidationError(
                {"size": [f"{attrs['content_type']} は {max_size // attachments.MB} MB までです。"]}
            )
        return attrs


# OpenAPI の部品の名前を MessageRequest にする
@extend_schema_serializer(component_name="Message")
class MessageCreateSerializer(serializers.ModelSerializer):
    attachments = NewAttachmentSerializer(
        many=True, required=False, max_length=attachments.MAX_ATTACHMENTS_PER_MESSAGE
    )

    class Meta:
        model = Message
        fields = ("body", "attachments")
        # 添付があれば本文は空でよい。添付も本文もないときは validate で拒む
        extra_kwargs: ClassVar = {"body": {"allow_blank": True}}

    def validate_attachments(self, value):
        if value and not attachments.attachments_enabled():
            raise serializers.ValidationError("この環境では添付ファイルを使えません。")
        return value

    def validate(self, attrs):
        if not attrs["body"] and not attrs.get("attachments"):
            blank_message = self.fields["body"].error_messages["blank"]
            raise serializers.ValidationError({"body": [blank_message]})
        return attrs

    def create(self, validated_data):
        new_attachments = validated_data.pop("attachments", [])
        message = Message.objects.create(**validated_data)
        for item in new_attachments:
            Attachment.objects.create(
                message=message, kind=attachments.kind_for(item["content_type"]), **item
            )
        return message


class AttachmentCompleteSerializer(serializers.Serializer):
    """S3 へのアップロードの成否。添付の id を並べる。"""

    uploaded = serializers.ListField(
        child=serializers.UUIDField(),
        max_length=attachments.MAX_ATTACHMENTS_PER_MESSAGE,
        required=False,
        default=list,
    )
    failed = serializers.ListField(
        child=serializers.UUIDField(),
        max_length=attachments.MAX_ATTACHMENTS_PER_MESSAGE,
        required=False,
        default=list,
    )


class AttachmentResultSerializer(serializers.Serializer):
    """1つの添付の処理の結果。status と display_status の片方か両方を入れる。"""

    id = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=[
            AttachmentStatus.READY,
            AttachmentStatus.INFECTED,
            AttachmentStatus.FAILED,
        ],
        required=False,
    )
    display_status = serializers.ChoiceField(
        choices=[AttachmentDisplayStatus.READY, AttachmentDisplayStatus.FAILED],
        required=False,
    )

    def validate(self, attrs):
        if "status" not in attrs and "display_status" not in attrs:
            raise serializers.ValidationError("status か display_status のどちらかが要ります。")
        return attrs


class AttachmentResultsSerializer(serializers.Serializer):
    message_id = serializers.IntegerField()
    results = AttachmentResultSerializer(
        many=True, allow_empty=False, max_length=attachments.MAX_ATTACHMENTS_PER_MESSAGE
    )


class AttachmentScanResultSerializer(serializers.Serializer):
    """GuardDuty の検査の結果。key は検査した S3 のオブジェクトのキー。"""

    # S3 のオブジェクトのキーは 1024 バイトまで
    key = serializers.CharField(max_length=1024)
    scan_status = serializers.ChoiceField(
        choices=[status for status in AttachmentScanStatus if status != AttachmentScanStatus.NONE]
    )
