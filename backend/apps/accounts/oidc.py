"""Cognito（OIDC）の認可コードのフロー。

Authlib が、state と nonce をセッションに置き、コールバックで次を確かめる。
- state がログインを始めたときのものと同じ
- ID トークンの署名（Cognito の JWKS）、発行者（iss）、クライアントの ID（aud）、期限（exp）、nonce
"""

from dataclasses import dataclass
from functools import cache
from urllib.parse import urlencode

from authlib.integrations.django_client import DjangoOAuth2App, OAuth
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

# Cognito のトークンと JWKS のエンドポイントを待つ秒数
HTTP_TIMEOUT_SECONDS = 10


@dataclass(frozen=True)
class CognitoSettings:
    app_origin: str
    issuer: str
    domain_url: str
    client_id: str
    client_secret: str

    @property
    def callback_url(self) -> str:
        return f"{self.app_origin}/api/login/callback/"

    @property
    def logout_url(self) -> str:
        """Cognito のセッションを終え、画面のトップに戻す URL。"""
        query = urlencode({"client_id": self.client_id, "logout_uri": f"{self.app_origin}/"})
        return f"{self.domain_url}/logout?{query}"


def cognito_settings() -> CognitoSettings:
    values = settings.COGNITO
    if values is None:
        msg = "settings.COGNITO が設定されていません"
        raise ImproperlyConfigured(msg)
    return CognitoSettings(
        app_origin=values["APP_ORIGIN"],
        issuer=values["ISSUER"],
        domain_url=values["DOMAIN_URL"],
        client_id=values["CLIENT_ID"],
        client_secret=values["CLIENT_SECRET"],
    )


@cache
def _client(config: CognitoSettings) -> DjangoOAuth2App:
    # 取ってきた JWKS はクライアントが持ち続け、知らない鍵の ID のトークンが来たら取り直す
    oauth = OAuth()
    return oauth.register(
        name="cognito",
        client_id=config.client_id,
        client_secret=config.client_secret,
        authorize_url=f"{config.domain_url}/oauth2/authorize",
        access_token_url=f"{config.domain_url}/oauth2/token",
        client_kwargs={"scope": "openid email profile", "default_timeout": HTTP_TIMEOUT_SECONDS},
        issuer=config.issuer,
        jwks_uri=f"{config.issuer}/.well-known/jwks.json",
        id_token_signing_alg_values_supported=["RS256"],
    )


def cognito_client() -> DjangoOAuth2App:
    return _client(cognito_settings())
