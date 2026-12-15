import importlib

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from apps.accounts.public_id import PUBLIC_ID_ALPHABET, PUBLIC_ID_LENGTH

display_name_migration = importlib.import_module("apps.accounts.migrations.0003_user_display_name")


@pytest.fixture
def old_apps(transactional_db):
    """DB を 0003 まで戻し、その時点のモデルを返す。テストの後に DB を最新に戻す。"""
    executor = MigrationExecutor(connection)
    target = [("accounts", "0003_user_display_name")]
    executor.migrate(target)
    yield executor.loader.project_state(target).apps
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())


def is_public_id(value):
    return len(value) == PUBLIC_ID_LENGTH and set(value) <= set(PUBLIC_ID_ALPHABET)


def test_transfer_names(old_apps):
    user_model = old_apps.get_model("accounts", "User")
    chosen = user_model.objects.create(username="alice", cognito_sub="sub-1", username_chosen=True)
    long_name = user_model.objects.create(
        username="b" * 40, cognito_sub="sub-2", username_chosen=True
    )
    not_chosen = user_model.objects.create(
        username="sub-3", cognito_sub="sub-3", username_chosen=False
    )
    local = user_model.objects.create(username="admin", cognito_sub=None, username_chosen=True)

    display_name_migration.transfer_names(old_apps, None)

    for user in (chosen, long_name, not_chosen, local):
        user.refresh_from_db()
    assert chosen.display_name == "alice"
    assert is_public_id(chosen.username)
    assert long_name.display_name == "b" * 30
    assert is_public_id(long_name.username)
    assert not_chosen.display_name == ""
    assert is_public_id(not_chosen.username)
    assert local.display_name == "admin"
    assert local.username == "admin"
    assert len({chosen.username, long_name.username, not_chosen.username}) == 3


def test_transfer_names_treats_empty_cognito_sub_as_local_user(old_apps):
    user_model = old_apps.get_model("accounts", "User")
    user = user_model.objects.create(username="e2e-alice", cognito_sub="", username_chosen=True)

    display_name_migration.transfer_names(old_apps, None)

    user.refresh_from_db()
    assert user.display_name == "e2e-alice"
    assert user.username == "e2e-alice"


def test_new_public_id_skips_used_ids(monkeypatch):
    candidates = iter("2222222233333333")
    monkeypatch.setattr(display_name_migration.secrets, "choice", lambda _: next(candidates))
    used = {"22222222"}

    assert display_name_migration._new_public_id(used) == "33333333"
    assert used == {"22222222", "33333333"}


def test_display_name_migration_is_irreversible():
    run_python = display_name_migration.Migration.operations[1]

    assert run_python.reversible is False


@pytest.mark.django_db
def test_insert_without_display_name_uses_db_default():
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO accounts_user (password, is_superuser, username, first_name, last_name,"
            " email, is_staff, is_active, date_joined, cognito_sub)"
            " VALUES ('!', false, 'oldver01', '', '', '', false, true, now(), 'sub-old')"
            " RETURNING display_name"
        )
        assert cursor.fetchone() == ("",)
