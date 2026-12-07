from functools import partial

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.permissions import HasChosenUsername
from apps.accounts.serializers import DetailSerializer
from apps.rooms import attachments
from apps.rooms.models import Membership, Message, Room
from apps.rooms.realtime import broadcast_message
from apps.rooms.serializers import (
    AttachmentCompleteSerializer,
    CreatedMessageSerializer,
    MemberSerializer,
    MessageCreateSerializer,
    MessageSerializer,
    RoomSerializer,
)

LATEST_MESSAGE_COUNT = 50


def member_rooms(user):
    return Room.objects.filter(memberships__user=user).select_related("created_by")


class RoomListCreateView(generics.ListCreateAPIView):
    permission_classes = (IsAuthenticated, HasChosenUsername)
    serializer_class = RoomSerializer

    def get_queryset(self):
        return member_rooms(self.request.user).order_by("-created_at", "-id")

    def perform_create(self, serializer):
        with transaction.atomic():
            room = serializer.save(created_by=self.request.user)
            Membership.objects.create(room=room, user=self.request.user)


class RoomDetailView(generics.RetrieveAPIView):
    permission_classes = (IsAuthenticated, HasChosenUsername)
    serializer_class = RoomSerializer
    lookup_url_kwarg = "room_id"

    def get_queryset(self):
        return member_rooms(self.request.user)


class MemberListCreateView(generics.ListCreateAPIView):
    permission_classes = (IsAuthenticated, HasChosenUsername)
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
    permission_classes = (IsAuthenticated, HasChosenUsername)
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
        latest_ids = (
            Message.objects.filter(room=self.room)
            .order_by("-id")
            .values("id")[:LATEST_MESSAGE_COUNT]
        )
        return (
            Message.objects.filter(id__in=latest_ids)
            .select_related("sender")
            .prefetch_related("attachments")
            .order_by("id")
        )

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
            transaction.on_commit(partial(broadcast_message, self.room.id, data))
        return Response(
            CreatedMessageSerializer(message, context=context).data,
            status=status.HTTP_201_CREATED,
        )


class AttachmentCompleteView(generics.GenericAPIView):
    """送った本人が、S3 へのアップロードの成否を知らせる。

    uploading の添付だけを processing か failed にするので、何回呼ばれても同じ結果になる。
    """

    permission_classes = (IsAuthenticated, HasChosenUsername)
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
            processing = attachments.complete_uploads(
                message,
                uploaded=set(serializer.validated_data["uploaded"]),
                failed=set(serializer.validated_data["failed"]),
            )
            if processing:
                transaction.on_commit(partial(attachments.start_processing, message, processing))
        message = (
            Message.objects.select_related("sender")
            .prefetch_related("attachments")
            .get(pk=message.pk)
        )
        return Response(MessageSerializer(message, context=self.get_serializer_context()).data)
