import pytest
from django.test import Client

from apps.accounts.models import User
from apps.rooms.models import Membership, Room

PUBLIC_ID = "k3x9p2mq"


@pytest.fixture
def newcomer(db):
    """Cognito で初めてログインし、表示名をまだ決めていない利用者。"""
    return User.objects.create(
        username=PUBLIC_ID, cognito_sub="0b6d6a4e-1111-2222-3333-444455556666"
    )


def set_display_name(client, display_name):
    return client.patch("/api/me/", {"display_name": display_name}, content_type="application/json")


def invite(client, room, public_id):
    return client.post(
        f"/api/rooms/{room.id}/members/", {"public_id": public_id}, content_type="application/json"
    )


@pytest.fixture
def alice_room(django_user_model):
    alice = django_user_model.objects.create_user(
        username="alice", password="pass-1234", display_name="山田"
    )
    room = Room.objects.create(name="週次定例", created_by=alice)
    Membership.objects.create(room=room, user=alice)
    return alice, room


def test_me_returns_null_display_name_until_chosen(client, newcomer):
    client.force_login(newcomer)

    assert client.get("/api/me/").json() == {
        "id": newcomer.id,
        "public_id": PUBLIC_ID,
        "display_name": None,
        "attachments_enabled": False,
        "avatar_url": None,
        "avatar_enabled": False,
    }


def test_set_display_name(client, newcomer):
    client.force_login(newcomer)

    response = set_display_name(client, "  山田 太郎  ")

    assert response.status_code == 200
    assert response.json() == {
        "id": newcomer.id,
        "public_id": PUBLIC_ID,
        "display_name": "山田 太郎",
        "attachments_enabled": False,
        "avatar_url": None,
        "avatar_enabled": False,
    }
    newcomer.refresh_from_db()
    assert newcomer.display_name == "山田 太郎"
    assert newcomer.username == PUBLIC_ID


def test_display_name_can_be_changed(client, newcomer):
    client.force_login(newcomer)
    set_display_name(client, "山田")

    response = set_display_name(client, "やまだ🍵")

    assert response.status_code == 200
    assert client.get("/api/me/").json()["display_name"] == "やまだ🍵"


def test_display_name_allows_30_characters(client, newcomer):
    client.force_login(newcomer)

    response = set_display_name(client, "あ" * 30)

    assert response.status_code == 200


def test_display_name_allows_duplicate(client, newcomer, alice_room):
    client.force_login(newcomer)

    response = set_display_name(client, "山田")

    assert response.status_code == 200
    assert User.objects.filter(display_name="山田").count() == 2


@pytest.mark.parametrize(
    ("display_name", "message"),
    [
        pytest.param("あ" * 31, "30文字より長くならない", id="31-characters"),
        pytest.param("   ", "この項目は空にできません。", id="whitespace-only"),
        pytest.param("", "この項目は空にできません。", id="empty"),
        pytest.param("山田\n太郎", "改行や制御文字は使えません。", id="newline"),
        pytest.param("山田\t太郎", "改行や制御文字は使えません。", id="tab"),
        pytest.param("山田\x07太郎", "改行や制御文字は使えません。", id="bell"),
        pytest.param("山田\x85太郎", "改行や制御文字は使えません。", id="next-line"),
    ],
)
def test_display_name_validates_rules(client, newcomer, display_name, message):
    client.force_login(newcomer)

    response = set_display_name(client, display_name)

    assert response.status_code == 400
    assert list(response.json()) == ["display_name"]
    assert message in response.json()["display_name"][0]
    newcomer.refresh_from_db()
    assert newcomer.display_name == ""


def test_patch_me_without_display_name_keeps_it(client, alice_room):
    alice, _ = alice_room
    client.force_login(alice)

    response = client.patch("/api/me/", {}, content_type="application/json")

    assert response.status_code == 200
    assert response.json()["display_name"] == "山田"


def test_patch_me_ignores_public_id(client, newcomer):
    client.force_login(newcomer)

    response = client.patch(
        "/api/me/",
        {"display_name": "山田", "public_id": "changed"},
        content_type="application/json",
    )

    assert response.status_code == 200
    newcomer.refresh_from_db()
    assert newcomer.username == PUBLIC_ID


def test_patch_me_requires_login(client, db):
    assert set_display_name(client, "山田").status_code == 403


def test_username_api_is_removed(client, newcomer):
    client.force_login(newcomer)

    response = client.post(
        "/api/me/username/", {"username": "bob"}, content_type="application/json"
    )

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/rooms/"),
        ("post", "/api/rooms/"),
        ("get", "/api/rooms/1/"),
        ("get", "/api/rooms/1/members/"),
        ("get", "/api/rooms/1/messages/"),
        ("post", "/api/rooms/1/messages/"),
    ],
)
def test_rooms_api_requires_display_name(client, newcomer, method, path):
    client.force_login(newcomer)

    response = getattr(client, method)(path, {}, content_type="application/json")

    assert response.status_code == 403
    assert response.json() == {"detail": "表示名を決めてから使ってください。"}


def test_newcomer_cannot_create_room(client, newcomer):
    client.force_login(newcomer)

    response = client.post("/api/rooms/", {"name": "雑談"}, content_type="application/json")

    assert response.status_code == 403
    assert not Room.objects.exists()


def test_user_without_display_name_cannot_be_invited(client, newcomer, alice_room):
    alice, room = alice_room
    client.force_login(alice)

    response = invite(client, room, PUBLIC_ID)

    assert response.status_code == 400
    assert response.json() == {"public_id": ["このIDの利用者はいません。"]}


def test_user_can_be_invited_after_setting_display_name(client, newcomer, alice_room):
    alice, room = alice_room
    client.force_login(newcomer)
    set_display_name(client, "山田")
    client.force_login(alice)

    response = invite(client, room, PUBLIC_ID)

    assert response.status_code == 201
    assert response.json()["user"] == {
        "id": newcomer.id,
        "public_id": PUBLIC_ID,
        "display_name": "山田",
        "avatar_url": None,
    }


@pytest.mark.django_db
def test_logout_ends_session_and_returns_top_without_cognito(client, django_user_model):
    client.force_login(django_user_model.objects.create_user(username="alice"))

    response = client.post("/api/logout/")

    assert response.status_code == 200
    assert response.json() == {"next_url": "/"}
    assert client.get("/api/me/").status_code == 403


@pytest.mark.django_db
def test_logout_requires_csrf_token_when_logged_in(django_user_model):

    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(django_user_model.objects.create_user(username="alice"))

    response = csrf_client.post("/api/logout/")

    assert response.status_code == 403
    assert csrf_client.get("/api/me/").status_code == 200
