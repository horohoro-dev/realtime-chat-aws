import logging
import uuid
from urllib.parse import urlencode

from authlib.integrations.django_client import OAuthError
from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET
from drf_spectacular.utils import OpenApiResponse, extend_schema
from joserfc.errors import JoseError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import APIException, Throttled
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import avatars
from apps.accounts.models import Avatar, AvatarStatus, User
from apps.accounts.oidc import cognito_client, cognito_settings
from apps.accounts.public_id import new_public_id
from apps.accounts.serializers import (
    AvatarCompleteResultSerializer,
    AvatarCompleteSerializer,
    AvatarStartSerializer,
    AvatarUploadSerializer,
    DetailSerializer,
    DisplayNameErrorSerializer,
    LogoutSerializer,
    MeSerializer,
    MeUpdateSerializer,
)

logger = logging.getLogger(__name__)

# ログインを始めたときの画面の URL。コールバックの後にここへ戻す
LOGIN_NEXT_SESSION_KEY = "accounts_login_next"

# config/urls.py が DEV_LOGIN_ENABLED のときに含める、DRF のログインの画面
DEV_LOGIN_PATH = "/api/auth/login/"

LOGIN_FAILED_MESSAGE = "ログインできませんでした。画面のトップから、もう一度ログインしてください。"

# 新しい利用者の ID が既存の ID と重複したときに作り直す回数の上限
PUBLIC_ID_ATTEMPTS = 5


def _safe_next(value: str | None) -> str:
    """同じオリジンの、/ で始まるパスだけを戻り先にする。"""
    if (
        value
        and value.startswith("/")
        and url_has_allowed_host_and_scheme(value, allowed_hosts=None)
    ):
        return value
    return "/"


@require_GET
def login(request: HttpRequest) -> HttpResponse:
    """ログインの入口。DEV_LOGIN_ENABLED なら仮のログインに、そうでなければ Cognito に飛ばす。"""
    next_url = _safe_next(request.GET.get("next"))
    if settings.DEV_LOGIN_ENABLED:
        query = urlencode({"next": next_url})
        return HttpResponseRedirect(f"{DEV_LOGIN_PATH}?{query}")
    request.session[LOGIN_NEXT_SESSION_KEY] = next_url
    return cognito_client().authorize_redirect(request, cognito_settings().callback_url)


def _login_failed() -> HttpResponse:
    return HttpResponse(
        LOGIN_FAILED_MESSAGE,
        status=status.HTTP_400_BAD_REQUEST,
        content_type="text/plain; charset=utf-8",
    )


def _get_or_create_cognito_user(sub: str, email: str) -> User:
    """sub の利用者を返す。いなければ、新しい ID を振り、表示名を決めていない利用者として作る。

    振った ID がほかの利用者と重複すると、IntegrityError を送出する。
    """
    with transaction.atomic():
        user, _ = User.objects.get_or_create(
            cognito_sub=sub,
            defaults={
                "username": new_public_id(),
                "email": email,
                "password": make_password(None),
            },
        )
    return user


def _user_for_cognito(sub: str, email: str) -> User:
    """sub の利用者を返す。ID が重複したら作り直し、PUBLIC_ID_ATTEMPTS 回目の重複は送出する。"""
    for attempt in range(1, PUBLIC_ID_ATTEMPTS):
        try:
            user = _get_or_create_cognito_user(sub, email)
            break
        except IntegrityError:
            logger.warning("新しい利用者の ID が重複したので作り直します: attempt=%s", attempt)
    else:
        user = _get_or_create_cognito_user(sub, email)
    if user.email != email:
        user.email = email
        user.save(update_fields=["email"])
    return user


@require_GET
def login_callback(request: HttpRequest) -> HttpResponse:
    """Cognito から認可コードを受け取り、ID トークンを検証して Django のセッションを作る。"""
    try:
        token = cognito_client().authorize_access_token(request)
    except (OAuthError, JoseError) as error:
        logger.warning("Cognito のログインを受け付けませんでした: %r", error)
        return _login_failed()

    claims = token.get("userinfo")
    if not claims:
        logger.warning("Cognito のトークンに、検証した ID トークンがありません")
        return _login_failed()

    try:
        user = _user_for_cognito(claims["sub"], claims.get("email", ""))
    except IntegrityError:
        logger.exception("新しい利用者の ID が重複し続けたので、ログインを受け付けませんでした")
        return _login_failed()
    if not user.is_active:
        logger.warning("無効にされた利用者のログインを受け付けませんでした: id=%s", user.pk)
        return _login_failed()

    next_url = _safe_next(request.session.pop(LOGIN_NEXT_SESSION_KEY, None))
    auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return HttpResponseRedirect(next_url)


@extend_schema(methods=["GET"], description="自分の情報を返す。", responses=MeSerializer)
@extend_schema(
    methods=["PATCH"],
    description="表示名を決める。決めた後も何度でも変えられる。",
    request=MeUpdateSerializer,
    responses={
        200: MeSerializer,
        400: OpenApiResponse(
            response=DisplayNameErrorSerializer, description="表示名が決まりに合わない"
        ),
    },
)
@api_view(["GET", "PATCH"])
def me(request: Request) -> Response:
    user = request.user
    if request.method == "PATCH":
        serializer = MeUpdateSerializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if "display_name" in serializer.validated_data:
            user.display_name = serializer.validated_data["display_name"]
            user.save(update_fields=["display_name"])
    return Response(MeSerializer(user).data)


class AvatarUnavailableError(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "この環境ではプロフィール画像を変えられません。"
    default_code = "avatar_unavailable"


def _require_avatar_enabled() -> None:
    if not avatars.avatar_enabled():
        raise AvatarUnavailableError


class AvatarView(APIView):
    @extend_schema(
        description=(
            "プロフィール画像の変更を始める。返す署名付き POST で S3 に画像を上げ、"
            "完了の API を呼ぶ。"
        ),
        request=AvatarStartSerializer,
        responses={
            201: AvatarUploadSerializer,
            400: OpenApiResponse(description="Content-Type か大きさが決まりに合わない"),
            429: OpenApiResponse(
                response=DetailSerializer, description="1時間に始められる回数を超えた"
            ),
            503: OpenApiResponse(
                response=DetailSerializer, description="この環境ではプロフィール画像を変えられない"
            ),
        },
    )
    def post(self, request: Request) -> Response:
        _require_avatar_enabled()
        serializer = AvatarStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            avatar, upload = avatars.start(
                request.user,
                serializer.validated_data["content_type"],
                serializer.validated_data["size"],
            )
        except avatars.AvatarLimitExceededError:
            raise Throttled(
                detail="画像を変えた回数が多すぎます。しばらくしてから試してください。"
            ) from None
        return Response(
            AvatarUploadSerializer({"id": avatar.id, "upload": upload}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        description="プロフィール画像を外す。画像がなくても 204 を返す。",
        responses={204: None},
    )
    def delete(self, request: Request) -> Response:
        avatars.remove(request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AvatarCompleteView(APIView):
    """S3 へのアップロードの成否を知らせ、画像の処理を進める。終わるまで繰り返し呼ぶ。

    何回呼んでも同じ結果になる。画像を作るのは、検査の結果が NO_THREATS_FOUND の画像を
    processing にした1回の呼び出しだけ。
    """

    @extend_schema(
        request=AvatarCompleteSerializer,
        responses={
            200: OpenApiResponse(
                response=AvatarCompleteResultSerializer,
                description="処理が終わった（ready、infected、failed）。ready なら me も返す",
            ),
            202: OpenApiResponse(
                response=AvatarCompleteResultSerializer,
                description="検査か処理の途中（scanning、processing）。2秒ほど後に呼び直す",
            ),
            400: OpenApiResponse(description="本文が不正"),
            404: OpenApiResponse(response=DetailSerializer, description="自分の画像でない"),
            503: OpenApiResponse(
                response=DetailSerializer, description="この環境ではプロフィール画像を変えられない"
            ),
        },
    )
    def post(self, request: Request, avatar_id: uuid.UUID) -> Response:
        _require_avatar_enabled()
        serializer = AvatarCompleteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            # 同じ画像の完了が同時に来ても Lambda を1回だけ呼ぶよう、行をロックしてから状態を進める
            avatar = get_object_or_404(
                Avatar.objects.select_for_update(), pk=avatar_id, user=request.user
            )
            started = avatars.advance(avatar, uploaded=serializer.validated_data["uploaded"])
        if started:
            avatars.process(avatar)
        result = {"status": avatar.status}
        if avatar.status == AvatarStatus.READY:
            request.user.refresh_from_db(fields=["avatar"])
            result["me"] = request.user
        in_progress = avatar.status in {AvatarStatus.SCANNING, AvatarStatus.PROCESSING}
        return Response(
            AvatarCompleteResultSerializer(result).data,
            status=status.HTTP_202_ACCEPTED if in_progress else status.HTTP_200_OK,
        )


@extend_schema(request=None, responses=LogoutSerializer)
@api_view(["POST"])
@permission_classes([AllowAny])
def logout(request: Request) -> Response:
    """Django のセッションを終え、画面が次に移る URL を返す。

    Cognito を使う環境では、Cognito のセッションも終える Cognito のログアウトの URL を返す。
    """
    auth_logout(request)
    next_url = "/" if settings.DEV_LOGIN_ENABLED else cognito_settings().logout_url
    return Response(LogoutSerializer({"next_url": next_url}).data)
