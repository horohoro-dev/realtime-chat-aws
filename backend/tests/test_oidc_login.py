import time
from urllib.parse import parse_qs, urlparse

import pytest
from authlib.integrations.django_client import DjangoOAuth2App
from joserfc import jwt
from joserfc.jwk import KeySet, RSAKey

from apps.accounts import oidc, views
from apps.accounts.models import User
from apps.accounts.public_id import PUBLIC_ID_ALPHABET, PUBLIC_ID_LENGTH

ISSUER = "https://cognito-idp.ap-northeast-1.amazonaws.com/ap-northeast-1_test"
CLIENT_ID = "test-client-id"
SUB = "0b6d6a4e-1111-2222-3333-444455556666"

SIGNING_KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key"})
OTHER_KEY = RSAKey.generate_key(2048, parameters={"kid": "test-key"})


@pytest.fixture
def cognito(settings, monkeypatch):
    """Cognito を使う環境の設定にし、トークンと JWKS のエンドポイントへの通信を差し替える。

    テストは issued に ID トークンを入れてから、コールバックを呼ぶ。
    """
    settings.DEV_LOGIN_ENABLED = False
    settings.COGNITO = {
        "APP_ORIGIN": "https://app.example.com",
        "ISSUER": ISSUER,
        "DOMAIN_URL": "https://auth.example.com",
        "CLIENT_ID": CLIENT_ID,
        "CLIENT_SECRET": "test-client-secret",
    }
    issued: dict[str, str] = {}

    def fetch_access_token(self, redirect_uri=None, **kwargs):
        assert redirect_uri == "https://app.example.com/api/login/callback/"
        assert kwargs["code"] == "test-code"
        return {"access_token": "test-access-token", "token_type": "Bearer", **issued}

    def fetch_jwk_set(self, force=False):
        return KeySet([SIGNING_KEY]).as_dict(private=False)

    monkeypatch.setattr(DjangoOAuth2App, "fetch_access_token", fetch_access_token)
    monkeypatch.setattr(DjangoOAuth2App, "fetch_jwk_set", fetch_jwk_set)
    oidc._client.cache_clear()
    yield issued
    oidc._client.cache_clear()


def id_token(login_nonce, key=SIGNING_KEY, **overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": SUB,
        "email": "alice@example.com",
        "token_use": "id",
        "iat": now,
        "exp": now + 3600,
        "nonce": login_nonce,
        **overrides,
    }
    return jwt.encode({"alg": "RS256", "kid": "test-key"}, claims, key)


def start_login(client, next_url="/rooms/1"):
    response = client.get("/api/login/", {"next": next_url})
    assert response.status_code == 302
    location = urlparse(response["Location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == (
        "https://auth.example.com/oauth2/authorize"
    )
    query = parse_qs(location.query)
    assert query["client_id"] == [CLIENT_ID]
    assert query["response_type"] == ["code"]
    assert query["redirect_uri"] == ["https://app.example.com/api/login/callback/"]
    assert query["scope"] == ["openid email"]
    return query["state"][0], query["nonce"][0]


def finish_login(client, state):
    return client.get("/api/login/callback/", {"code": "test-code", "state": state})


@pytest.mark.django_db
def test_callback_creates_user_with_public_id_and_without_display_name(client, cognito):
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce)

    response = finish_login(client, state)

    assert response.status_code == 302
    assert response["Location"] == "/rooms/1"
    user = User.objects.get(cognito_sub=SUB)
    assert user.email == "alice@example.com"
    assert len(user.username) == PUBLIC_ID_LENGTH
    assert set(user.username) <= set(PUBLIC_ID_ALPHABET)
    assert user.display_name == ""
    assert user.has_usable_password() is False
    assert client.get("/api/me/").json() == {
        "id": user.id,
        "public_id": user.username,
        "display_name": None,
        "attachments_enabled": False,
        "avatar_url": None,
        "avatar_enabled": False,
    }


@pytest.mark.django_db
def test_callback_regenerates_public_id_on_collision(client, cognito, monkeypatch):
    User.objects.create(username="takenid2", cognito_sub="other-sub")
    generated = iter(["takenid2", "takenid2", "freshid3"])
    monkeypatch.setattr(views, "new_public_id", lambda: next(generated))
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce)

    response = finish_login(client, state)

    assert response.status_code == 302
    assert User.objects.get(cognito_sub=SUB).username == "freshid3"


@pytest.mark.django_db
def test_callback_fails_after_repeated_public_id_collisions(client, cognito, monkeypatch):
    User.objects.create(username="takenid2", cognito_sub="other-sub")
    calls = []

    def taken_id():
        calls.append(1)
        return "takenid2"

    monkeypatch.setattr(views, "new_public_id", taken_id)
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce)

    response = finish_login(client, state)

    assert response.status_code == 400
    assert len(calls) == views.PUBLIC_ID_ATTEMPTS
    assert not User.objects.filter(cognito_sub=SUB).exists()


@pytest.mark.django_db
def test_second_login_reuses_user_and_updates_email(client, cognito):
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce)
    finish_login(client, state)
    client.logout()

    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce, email="alice2@example.com")
    response = finish_login(client, state)

    assert response.status_code == 302
    assert User.objects.filter(cognito_sub=SUB).count() == 1
    user = User.objects.get(cognito_sub=SUB)
    assert user.email == "alice2@example.com"
    assert client.get("/api/me/").json()["id"] == user.id


@pytest.mark.django_db
@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"iss": "https://cognito-idp.ap-northeast-1.amazonaws.com/other"}, id="iss"),
        pytest.param({"aud": "other-client-id"}, id="aud"),
        pytest.param({"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200}, id="exp"),
        pytest.param({"nonce": "other-nonce"}, id="nonce"),
    ],
)
def test_callback_rejects_invalid_id_token(client, cognito, overrides):
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce, **overrides)

    response = finish_login(client, state)

    assert response.status_code == 400
    assert not User.objects.exists()
    assert client.get("/api/me/").status_code == 403


@pytest.mark.django_db
def test_callback_rejects_token_signed_by_other_key(client, cognito):
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce, key=OTHER_KEY)

    response = finish_login(client, state)

    assert response.status_code == 400
    assert not User.objects.exists()


@pytest.mark.django_db
def test_callback_rejects_unknown_state(client, cognito):
    _, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce)

    response = finish_login(client, "unknown-state")

    assert response.status_code == 400
    assert not User.objects.exists()


@pytest.mark.django_db
def test_callback_rejects_cognito_error(client, cognito):
    start_login(client)

    response = client.get("/api/login/callback/", {"error": "access_denied"})

    assert response.status_code == 400


@pytest.mark.django_db
def test_callback_rejects_inactive_user(client, cognito):
    User.objects.create(username="alice", cognito_sub=SUB, is_active=False)
    state, nonce = start_login(client)
    cognito["id_token"] = id_token(nonce)

    response = finish_login(client, state)

    assert response.status_code == 400
    assert client.get("/api/me/").status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("next_url", ["https://evil.example.com/", "//evil.example.com/", ""])
def test_login_ignores_next_outside_app(client, cognito, next_url):
    state, nonce = start_login(client, next_url)
    cognito["id_token"] = id_token(nonce)

    response = finish_login(client, state)

    assert response["Location"] == "/"


@pytest.mark.django_db
def test_login_redirects_to_dev_login_when_enabled(client):
    response = client.get("/api/login/", {"next": "/rooms/1"})

    assert response.status_code == 302
    assert response["Location"] == "/api/auth/login/?next=%2Frooms%2F1"


@pytest.mark.django_db
def test_logout_returns_cognito_logout_url(client, cognito, django_user_model):
    client.force_login(django_user_model.objects.create_user(username="alice"))

    response = client.post("/api/logout/")

    assert response.status_code == 200
    assert response.json() == {
        "next_url": "https://auth.example.com/logout?client_id=test-client-id"
        "&logout_uri=https%3A%2F%2Fapp.example.com%2F"
    }
    assert client.get("/api/me/").status_code == 403
