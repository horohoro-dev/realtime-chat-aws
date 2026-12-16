import hmac
from functools import partial

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import avatars
from apps.accounts.permissions import HasDisplayName
from apps.accounts.serializers import DetailSerializer
from apps.rooms import attachments
from apps.rooms.models import Attachment, Membership, Message, Room
from apps.rooms.realtime import broadcast_message, broadcast_message_updated
from apps.rooms.serializers import (
    AttachmentCompleteSerializer,
    AttachmentResultsSerializer,
    AttachmentScanResultSerializer,
    CreatedMessageSerializer,
    MemberSerializer,
    MessageCreateSerializer,
    MessageSerializer,
    RoomSerializer,
)

LATEST_MESSAGE_COUNT = 50


def member_rooms(user):
    return Room.objects.filter(memberships__user=user).select_related("created_by")


def _message_with_attachments(message_id: int) -> Message:
    return (
        Message.objects.select_related("sender").prefetch_related("attachments").get(pk=message_id)
    )


def _visible_attachment_ids(message: Message) -> list[str]:
    return [str(a.id) for a in message.attachments.all() if attachments.is_visible(a)]


def _broadcast_updated_message(message_id: int) -> None:
    """呼んだ時点の DB のメッセージを、message.updated として配る。コミットの後に呼ぶ。"""
    message = _message_with_attachments(message_id)
    broadcast_message_updated(
        message.room_id, MessageSerializer(message).data, _visible_attachment_ids(message)
    )


def messages_visible_to(user, room: Room):
    """user が見るルームのメッセージと、添付を絞った prefetch。

    送った本人には、すべての添付を返す。ほかの人には、出せる添付と出せる添付だった expired だけを
    返し、本文が空でそれが1つもないメッセージは返さない。
    """
    own = Q(sender=user)
    visible_attachments = Attachment.objects.filter(attachments.VISIBLE_ATTACHMENT)
    has_visible = Exists(visible_attachments.filter(message=OuterRef("pk")))
    return (
        Message.objects.filter(room=room)
        .filter(own | ~Q(body="") | has_visible)
        .select_related("sender")
        .prefetch_related(
            Prefetch(
                "attachments",
                queryset=Attachment.objects.filter(
                    Q(message__sender=user) | attachments.VISIBLE_ATTACHMENT
                ),
            )
        )
    )


class RoomListCreateView(generics.ListCreateAPIView):
    permission_classes = (IsAuthenticated, HasDisplayName)
    serializer_class = RoomSerializer

    def get_queryset(self):
        return member_rooms(self.request.user).order_by("-created_at", "-id")

    def perform_create(self, serializer):
        with transaction.atomic():
            room = serializer.save(created_by=self.request.user)
            Membership.objects.create(room=room, user=self.request.user)


class RoomDetailView(generics.RetrieveAPIView):
    permission_classes = (IsAuthenticated, HasDisplayName)
    serializer_class = RoomSerializer
    lookup_url_kwarg = "room_id"

    def get_queryset(self):
        return member_rooms(self.request.user)


class MemberListCreateView(generics.ListCreateAPIView):
    permission_classes = (IsAuthenticated, HasDisplayName)
    serializer_class = MemberSerializer

    @cached_property
    def room(self):
        return get_object_or_404(member_rooms(self.request.user), pk=self.kwargs["room_id"])

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["room"] = self.room
        return context

    def get_queryset(self):
        return (
            Membership.objects.filter(room=self.room)
            .select_related("user")
            .order_by("joined_at", "id")
        )


class MessageListCreateView(generics.ListCreateAPIView):
    permission_classes = (IsAuthenticated, HasDisplayName)
    serializer_class = MessageSerializer

    @cached_property
    def room(self):
        return get_object_or_404(member_rooms(self.request.user), pk=self.kwargs["room_id"])

    def get_serializer_context(self):
        # メンバーでないルームとないルームは、本文が不正でも 404 にする。
        # DRF は本文を検査する前にこの context を作るので、ここでルームを取る
        context = super().get_serializer_context()
        context["room"] = self.room
        return context

    def get_queryset(self):
        messages = messages_visible_to(self.request.user, self.room)
        latest_ids = messages.order_by("-id").values("id")[:LATEST_MESSAGE_COUNT]
        return messages.filter(id__in=latest_ids).order_by("id")

    @extend_schema(request=MessageCreateSerializer, responses={201: CreatedMessageSerializer})
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def create(self, request, *_args, **_kwargs):
        context = self.get_serializer_context()
        serializer = MessageCreateSerializer(data=request.data, context=context)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            message = serializer.save(room=self.room, sender=request.user)
            # ほかの人に配る形には、アップロードの署名付き POST を含めない
            data = MessageSerializer(message, context=context).data
            visible_ids = _visible_attachment_ids(message)
            transaction.on_commit(partial(broadcast_message, self.room.id, data, visible_ids))
        return Response(
            CreatedMessageSerializer(message, context=context).data,
            status=status.HTTP_201_CREATED,
        )


class AttachmentCompleteView(generics.GenericAPIView):
    """送った本人が、S3 へのアップロードの成否を知らせる。

    uploading の添付だけを processing か failed にするので、何回呼ばれても同じ結果になる。
    """

    permission_classes = (IsAuthenticated, HasDisplayName)
    serializer_class = AttachmentCompleteSerializer

    @extend_schema(
        responses={
            200: MessageSerializer,
            400: OpenApiResponse(description="本文が不正か、この環境では添付ファイルを使えない"),
            403: OpenApiResponse(response=DetailSerializer, description="送った本人でない"),
            404: OpenApiResponse(
                response=DetailSerializer, description="ルームのメンバーでないか、メッセージがない"
            ),
        },
    )
    def post(self, request: Request, room_id: int, message_id: int) -> Response:
        room = get_object_or_404(member_rooms(request.user), pk=room_id)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not attachments.attachments_enabled():
            raise ValidationError({"detail": "この環境では添付ファイルを使えません。"})
        with transaction.atomic():
            # 同じメッセージの完了が同時に来ても、実行を1回だけ始めるよう、行をロックする
            message = get_object_or_404(
                Message.objects.select_for_update(), room=room, pk=message_id
            )
            if message.sender_id != request.user.id:
                raise PermissionDenied("メッセージを送った本人だけが呼べます。")
            changed, to_start = attachments.complete_uploads(
                message,
                uploaded=set(serializer.validated_data["uploaded"]),
                failed=set(serializer.validated_data["failed"]),
            )
            if to_start:
                transaction.on_commit(partial(attachments.start_processing, message, to_start))
            # 実行を始められずに failed にした添付も配るよう、実行を始めた後に配る
            if changed:
                transaction.on_commit(partial(_broadcast_updated_message, message.id))
        message = _message_with_attachments(message.pk)
        return Response(MessageSerializer(message, context=self.get_serializer_context()).data)


def _check_internal_token(request: Request) -> None:
    expected = settings.INTERNAL_API_TOKEN
    if not expected:
        raise NotFound
    given = request.headers.get("X-Internal-Token", "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise PermissionDenied("X-Internal-Token が違います。")


class AttachmentResultsView(APIView):
    """添付の処理の結果を受ける内部の API。

    ヘッダー X-Internal-Token を settings.INTERNAL_API_TOKEN と比べる。設定がなければ 404。
    セッションと CSRF は使わない。添付が変わったときだけ、コミットの後に message.updated を配る。
    """

    authentication_classes = ()
    permission_classes = ()

    @extend_schema(exclude=True)
    def post(self, request: Request) -> Response:
        _check_internal_token(request)
        serializer = AttachmentResultsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            # 同じメッセージの結果が同時に来ても、1つずつ反映して配る
            message = get_object_or_404(
                Message.objects.select_for_update(), pk=serializer.validated_data["message_id"]
            )
            if attachments.apply_results(message, serializer.validated_data["results"]):
                transaction.on_commit(partial(_broadcast_updated_message, message.id))
        return Response(status=status.HTTP_204_NO_CONTENT)


def _start_processing_and_broadcast_failures(message: Message, attachment: Attachment) -> None:
    """添付の処理を始める。始められずに failed にしたときだけ、message.updated を配る。"""
    if not attachments.start_processing(message, [attachment]):
        _broadcast_updated_message(message.id)


class AttachmentScanResultsView(APIView):
    """GuardDuty の検査の結果を受ける内部の API。

    認証は AttachmentResultsView と同じ。添付がないキーと、検査の結果がすでにある添付は、
    ログに残して何もしない。アップロードの完了が済んだ添付は、コミットの後に処理を始める。
    キーが avatar-uploads/ で始まるものはプロフィール画像の検査の結果で、記録だけする。
    """

    authentication_classes = ()
    permission_classes = ()

    @extend_schema(exclude=True)
    def post(self, request: Request) -> Response:
        _check_internal_token(request)
        serializer = AttachmentScanResultSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        key = serializer.validated_data["key"]
        if avatars.is_upload_key(key):
            avatars.record_scan_result(key, serializer.validated_data["scan_status"])
            return Response(status=status.HTTP_204_NO_CONTENT)
        found = attachments.find_by_original_key(key)
        if found is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        message_id, attachment_id = found
        with transaction.atomic():
            # 同じメッセージのアップロードの完了と同時に来ても、処理を1回だけ始めるよう、
            # アップロードの完了の API と同じくメッセージの行をロックする
            message = Message.objects.select_for_update().get(pk=message_id)
            to_start = attachments.record_scan_result(
                message, attachment_id, serializer.validated_data["scan_status"]
            )
            if to_start is not None:
                transaction.on_commit(
                    partial(_start_processing_and_broadcast_failures, message, to_start)
                )
        return Response(status=status.HTTP_204_NO_CONTENT)
