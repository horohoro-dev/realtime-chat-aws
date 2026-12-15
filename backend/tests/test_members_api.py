import pytest
from rest_framework.exceptions import ValidationError

from apps.rooms.models import Membership, Room
from apps.rooms.serializers import MemberSerializer


@pytest.fixture
def alice(django_user_model):
    return django_user_model.objects.create_user(
        username="alice", password="pass-1234", display_name="Alice"
    )


@pytest.fixture
def bob(django_user_model):
    return django_user_model.objects.create_user(
        username="bob", password="pass-1234", display_name="Bob"
    )


@pytest.fixture
def carol(django_user_model):
    return django_user_model.objects.create_user(
        username="carol", password="pass-1234", display_name="Carol"
    )


def make_room(name, creator, members=()):
    room = Room.objects.create(name=name, created_by=creator)
    for user in (creator, *members):
        Membership.objects.create(room=room, user=user)
    return room


def invite(client, room_id, public_id):
    return client.post(
        f"/api/rooms/{room_id}/members/", {"public_id": public_id}, content_type="application/json"
    )


@pytest.mark.django_db
def test_list_returns_members_in_joined_order(client, alice, bob, carol):
    room = make_room("general", alice, members=[carol, bob])
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/members/")

    assert response.status_code == 200
    body = response.json()
    assert [member["user"]["public_id"] for member in body] == ["alice", "carol", "bob"]
    assert set(body[0]) == {"user", "joined_at"}
    assert body[0]["user"] == {
        "id": alice.id,
        "public_id": "alice",
        "display_name": "Alice",
        "avatar_url": None,
    }


@pytest.mark.django_db
def test_list_orders_by_id_when_joined_at_is_equal(client, alice, bob, carol):
    room = make_room("general", alice, members=[carol, bob])
    same_time = Membership.objects.get(room=room, user=alice).joined_at
    Membership.objects.filter(room=room).update(joined_at=same_time)
    client.force_login(alice)

    response = client.get(f"/api/rooms/{room.id}/members/")

    assert [member["user"]["public_id"] for member in response.json()] == [
        "alice",
        "carol",
        "bob",
    ]


@pytest.mark.django_db
def test_invite_returns_201_and_invitee_sees_room(client, alice, bob):
    room = make_room("general", alice)
    client.force_login(alice)

    response = invite(client, room.id, "bob")

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"user", "joined_at"}
    assert body["user"] == {
        "id": bob.id,
        "public_id": "bob",
        "display_name": "Bob",
        "avatar_url": None,
    }
    assert Membership.objects.filter(room=room, user=bob).exists()

    client.force_login(bob)
    rooms = client.get("/api/rooms/")
    assert [item["id"] for item in rooms.json()] == [room.id]


@pytest.mark.django_db
def test_invite_rejects_unknown_public_id(client, alice):
    room = make_room("general", alice)
    client.force_login(alice)

    response = invite(client, room.id, "nobody")

    assert response.status_code == 400
    assert response.json() == {"public_id": ["このIDの利用者はいません。"]}
    assert Membership.objects.filter(room=room).count() == 1


@pytest.mark.django_db
def test_invite_rejects_existing_member(client, alice, bob):
    room = make_room("general", alice, members=[bob])
    client.force_login(alice)

    response = invite(client, room.id, "bob")

    assert response.status_code == 400
    assert response.json() == {"public_id": ["すでにこのルームのメンバーです。"]}
    assert Membership.objects.filter(room=room, user=bob).count() == 1


@pytest.mark.django_db
def test_invite_strips_whitespace_around_public_id(client, alice, bob):
    room = make_room("general", alice)
    client.force_login(alice)

    response = invite(client, room.id, "  bob\n")

    assert response.status_code == 201
    assert Membership.objects.filter(room=room, user=bob).exists()


@pytest.mark.django_db
def test_invite_is_case_sensitive(client, alice, bob):
    room = make_room("general", alice)
    client.force_login(alice)

    response = invite(client, room.id, "BOB")

    assert response.status_code == 400
    assert not Membership.objects.filter(room=room, user=bob).exists()


@pytest.mark.django_db
def test_invite_rejects_user_without_display_name(client, alice, bob):
    room = make_room("general", alice)
    bob.display_name = ""
    bob.save()
    client.force_login(alice)

    response = invite(client, room.id, "bob")

    assert response.status_code == 400
    assert response.json() == {"public_id": ["このIDの利用者はいません。"]}
    assert not Membership.objects.filter(room=room, user=bob).exists()


@pytest.mark.django_db
def test_invite_rejects_inactive_user(client, alice, bob):
    room = make_room("general", alice)
    bob.is_active = False
    bob.save()
    client.force_login(alice)

    response = invite(client, room.id, "bob")

    assert response.status_code == 400
    assert "public_id" in response.json()
    assert not Membership.objects.filter(room=room, user=bob).exists()


@pytest.mark.django_db
def test_invite_rejects_member_added_after_validation(alice, bob):
    room = make_room("general", alice)
    serializer = MemberSerializer(data={"public_id": "bob"}, context={"room": room})
    assert serializer.is_valid()
    Membership.objects.create(room=room, user=bob)

    with pytest.raises(ValidationError) as error:
        serializer.save()

    assert "public_id" in error.value.detail
    assert Membership.objects.filter(room=room, user=bob).count() == 1


@pytest.mark.django_db
def test_invite_rejects_missing_public_id(client, alice):
    room = make_room("general", alice)
    client.force_login(alice)

    response = client.post(f"/api/rooms/{room.id}/members/", {}, content_type="application/json")

    assert response.status_code == 400
    assert "public_id" in response.json()


@pytest.mark.django_db
def test_members_api_returns_404_for_non_member(client, alice, bob, carol):
    room = make_room("secret", bob)
    client.force_login(alice)

    assert client.get(f"/api/rooms/{room.id}/members/").status_code == 404
    assert invite(client, room.id, "carol").status_code == 404
    assert not Membership.objects.filter(room=room, user=carol).exists()


@pytest.mark.django_db
def test_members_api_returns_404_for_missing_room(client, alice):
    client.force_login(alice)

    assert client.get("/api/rooms/999999/members/").status_code == 404
    assert invite(client, 999999, "alice").status_code == 404


@pytest.mark.django_db
def test_members_api_returns_403_when_not_logged_in(client, alice):
    room = make_room("general", alice)

    assert client.get(f"/api/rooms/{room.id}/members/").status_code == 403
    assert invite(client, room.id, "alice").status_code == 403
