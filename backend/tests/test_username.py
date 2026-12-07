import pytest
from django.test import Client

from apps.accounts.models import User
from apps.rooms.models import Membership, Room

SUB = "0b6d6a4e-1111-2222-3333-444455556666"


@pytest.fixture
def newcomer(db):
    """Cognito で初めてログインし、利用者名をまだ決めていない利用者。"""
    return User.objects.create(username=SUB, cognito_sub=SUB, username_chosen=False)


def choose(client, username):
    return client.post("/api/me/username/", {"username": username}, content_type="application/json")


def invite(client, room, username):
    return client.post(
        f"/api/rooms/{room.id}/members/", {"username": username}, content_type="application/json"
    )


@pytest.fixture
def alice_room(client, django_user_model):
    alice = django_user_model.objects.create_user(username="alice", password="pass-1234")
    room = Room.objects.create(name="週次定例", created_by=alice)
    Membership.objects.create(room=room, user=alice)
    return alice, room


def test_me_returns_null_username_until_chosen(client, newcomer):
    client.force_login(newcomer)

    assert client.get("/api/me/").json() == {
        "id": newcomer.id,
        "username": None,
        "attachments_enabled": False,
    }


def test_choose_username(client, newcomer):
    client.force_login(newcomer)

    response = choose(client, "bob")

    assert response.status_code == 200
    assert response.json() == {"id": newcomer.id, "username": "bob", "attachments_enabled": False}
    newcomer.refresh_from_db()
    assert newcomer.username == "bob"
    assert newcomer.username_chosen is True
    assert client.get("/api/me/").json()["username"] == "bob"


@pytest.mark.parametrize(
    ("username", "message"),
    [
        ("", "この項目は空にできません。"),
        ("bob smith", "有効なユーザー名を入力してください"),
        ("b" * 151, "150文字より長くならない"),
    ],
)
def test_choose_username_validates_rules(client, newcomer, username, message):
    client.force_login(newcomer)

    response = choose(client, username)

    assert response.status_code == 400
    assert message in response.json()["username"][0]
    newcomer.refresh_from_db()
    assert newcomer.username_chosen is False


def test_choose_username_rejects_taken_name(client, newcomer, alice_room):
    client.force_login(newcomer)

    response = choose(client, "alice")

    assert response.status_code == 400
    assert "username" in response.json()


def test_cannot_change_chosen_username(client, django_user_model):
    alice = django_user_model.objects.create_user(username="alice", password="pass-1234")
    client.force_login(alice)

    response = choose(client, "alice2")

    assert response.status_code == 409
    alice.refresh_from_db()
    assert alice.username == "alice"


def test_choose_username_requires_login(client, db):
    assert choose(client, "bob").status_code == 403


def test_choose_username_keeps_other_fields(client, newcomer):
    client.force_login(newcomer)
    User.objects.filter(pk=newcomer.pk).update(email="new@example.com")

    choose(client, "bob")

    newcomer.refresh_from_db()
    assert newcomer.username == "bob"
    assert newcomer.email == "new@example.com"


def test_choose_username_rechecks_locked_row(client, newcomer):
    """要求を受けた後にほかの要求が利用者名を決めていたら、409 にする。"""
    client.force_login(newcomer)
    User.objects.filter(pk=newcomer.pk).update(username="carol", username_chosen=True)

    response = choose(client, "bob")

    assert response.status_code == 409
    newcomer.refresh_from_db()
    assert newcomer.username == "carol"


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
def test_rooms_api_requires_chosen_username(client, newcomer, method, path):
    client.force_login(newcomer)

    response = getattr(client, method)(path, {}, content_type="application/json")

    assert response.status_code == 403
    assert response.json() == {"detail": "利用者名を決めてから使ってください。"}


def test_newcomer_cannot_create_room(client, newcomer):
    client.force_login(newcomer)

    response = client.post("/api/rooms/", {"name": "雑談"}, content_type="application/json")

    assert response.status_code == 403
    assert not Room.objects.exists()


def test_user_without_username_cannot_be_invited(client, newcomer, alice_room):
    alice, room = alice_room
    client.force_login(alice)

    response = invite(client, room, SUB)

    assert response.status_code == 400
    assert response.json() == {"username": ["この利用者名の利用者はいません。"]}


def test_user_can_be_invited_after_choosing_username(client, newcomer, alice_room):
    alice, room = alice_room
    client.force_login(newcomer)
    choose(client, "bob")
    client.force_login(alice)

    response = invite(client, room, "bob")

    assert response.status_code == 201
    assert response.json()["user"] == {"id": newcomer.id, "username": "bob"}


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
