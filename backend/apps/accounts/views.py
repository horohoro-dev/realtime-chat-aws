import logging
from urllib.parse import urlencode

from authlib.integrations.django_client import OAuthError
from django.conf import settings
from django.contrib.auth import login as auth_login
from django.contrib.auth import logout as auth_logout
from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET
from drf_spectacular.utils import OpenApiResponse, extend_schema
from joserfc.errors import JoseError
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import User
from apps.accounts.oidc import cognito_client, cognito_settings
from apps.accounts.serializers import (
    DetailSerializer,
    LogoutSerializer,
    MeSerializer,
    UsernameErrorSerializer,
    UsernameSerializer,
)

logger = logging.getLogger(__name__)

# ログインを始めたときの画面の URL。コールバックの後にここへ戻す
LOGIN_NEXT_SESSION_KEY = "accounts_login_next"

# config/urls.py が DEV_LOGIN_ENABLED のときに含める、DRF のログインの画面
DEV_LOGIN_PATH = "/api/auth/login/"

LOGIN_FAILED_MESSAGE = "ログインできませんでした。画面のトップから、もう一度ログインしてください。"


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
    # Cognito のマネージドログインは、1時間のセッションの Cookie が残っていると、
    # パスワードを聞かずにログインさせる。ログアウトの途中で Cognito のログアウトに
    # 移れなかったときに、その Cookie で黙ってログインし直さないよう、毎回サインインさせる
    return cognito_client().authorize_redirect(
        request, cognito_settings().callback_url, prompt="login"
    )


def _login_failed() -> HttpResponse:
    return HttpResponse(
        LOGIN_FAILED_MESSAGE,
        status=status.HTTP_400_BAD_REQUEST,
        content_type="text/plain; charset=utf-8",
    )


def _user_for_cognito(sub: str, email: str) -> User:
    """sub の利用者を返す。いなければ、利用者名を決めていない利用者として作る。"""
    with transaction.atomic():
        user, created = User.objects.get_or_create(
            cognito_sub=sub,
            defaults={
                # 利用者名は重複できないので、決めるまでは重複しない sub を入れておく
                "username": sub,
                "username_chosen": False,
                "email": email,
                "password": make_password(None),
            },
        )
    if not created and user.email != email:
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

    user = _user_for_cognito(claims["sub"], claims.get("email", ""))
    if not user.is_active:
        logger.warning("無効にされた利用者のログインを受け付けませんでした: id=%s", user.pk)
        return _login_failed()

    next_url = _safe_next(request.session.pop(LOGIN_NEXT_SESSION_KEY, None))
    auth_login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return HttpResponseRedirect(next_url)


@extend_schema(responses=MeSerializer)
@api_view(["GET"])
def me(request: Request) -> Response:
    return Response(MeSerializer(request.user).data)


@extend_schema(
    request=UsernameSerializer,
    responses={
        200: MeSerializer,
        400: OpenApiResponse(
            response=UsernameErrorSerializer,
            description="利用者名が決まりに合わないか、ほかの人が使っている",
        ),
        409: OpenApiResponse(response=DetailSerializer, description="利用者名はもう決まっている"),
    },
)
@api_view(["POST"])
def choose_username(request: Request) -> Response:
    """Cognito で初めてログインした利用者が、利用者名を1回だけ決める。"""
    try:
        with transaction.atomic():
            # 同じ利用者の要求が同時に来ても1つだけが通るよう、行をロックしてから確かめる
            user = User.objects.select_for_update().get(pk=request.user.pk)
            if user.username_chosen:
                return Response(
                    {"detail": "利用者名はもう決まっています。"}, status=status.HTTP_409_CONFLICT
                )
            serializer = UsernameSerializer(user, data=request.data)
            serializer.is_valid(raise_exception=True)
            user.username = serializer.validated_data["username"]
            user.username_chosen = True
            user.save(update_fields=["username", "username_chosen"])
    except IntegrityError:
        return Response(
            {"username": ["この利用者名はほかの人が使っています。"]},
            status=status.HTTP_400_BAD_REQUEST,
        )
    return Response(MeSerializer(user).data)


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
