import uuid

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.db import connection
from psycopg import sql

from apps.database.backends.iam_postgresql import base as iam_base
from apps.database.management.commands.grant_app_db_user import RDS_IAM_ROLE


@pytest.fixture
def iam_wrapper():
    def build(**settings_dict):
        settings_dict = {
            "ENGINE": "apps.database.backends.iam_postgresql",
            "HOST": "db.example.com",
            "PORT": "6543",
            "NAME": "chat",
            "USER": "rc_app",
            "PASSWORD": "",
            "AWS_REGION": "ap-northeast-1",
            "OPTIONS": {"sslmode": "require"},
            "TIME_ZONE": None,
            **settings_dict,
        }
        return iam_base.DatabaseWrapper(settings_dict)

    return build


def test_iam_backend_uses_auth_token_as_password(iam_wrapper, monkeypatch):
    calls = []

    def fake_token(**kwargs):
        calls.append(kwargs)
        return f"token-{len(calls)}"

    monkeypatch.setattr(iam_base, "generate_auth_token", fake_token)
    wrapper = iam_wrapper()

    first = wrapper.get_connection_params()
    second = wrapper.get_connection_params()

    assert first["password"] == "token-1"
    assert second["password"] == "token-2"
    assert first["user"] == "rc_app"
    assert first["sslmode"] == "require"
    assert calls[0] == {
        "host": "db.example.com",
        "port": 6543,
        "user": "rc_app",
        "region": "ap-northeast-1",
    }


@pytest.mark.parametrize("missing", ["HOST", "USER", "AWS_REGION"])
def test_iam_backend_requires_settings(iam_wrapper, monkeypatch, missing):
    monkeypatch.setattr(iam_base, "generate_auth_token", lambda **_: "token")

    with pytest.raises(ImproperlyConfigured, match=missing):
        iam_wrapper(**{missing: ""}).get_connection_params()


def test_generate_auth_token_signs_locally(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-only-access-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-only-secret-key")
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.delenv("AWS_PROFILE", raising=False)

    token = iam_base.generate_auth_token(
        host="db.example.com", port=5432, user="rc_app", region="ap-northeast-1"
    )

    assert token.startswith("db.example.com:5432/?Action=connect&DBUser=rc_app&")
    assert "X-Amz-Signature=" in token


def _execute(statement, params=None):
    with connection.cursor() as cursor:
        cursor.execute(statement, params)
        return cursor.fetchone() if cursor.description else None


def _privilege(function, user, target, privilege):
    query = sql.SQL("SELECT {}(%s, %s, %s)").format(sql.Identifier(function))
    return _execute(query, [user, target, privilege])[0]


@pytest.fixture
def rds_iam_role():
    """テストの DB に RDS の rds_iam ロールを作る。ロールの作成はテストのトランザクションで戻る。"""
    if _execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [RDS_IAM_ROLE]) is None:
        _execute(sql.SQL("CREATE ROLE {}").format(sql.Identifier(RDS_IAM_ROLE)))


@pytest.fixture
def app_user():
    return f"test_app_{uuid.uuid4().hex[:12]}"


@pytest.mark.django_db
@pytest.mark.usefixtures("rds_iam_role")
def test_grant_app_db_user_creates_user_with_read_write(app_user):
    call_command("grant_app_db_user", username=app_user)

    rolcanlogin, rolpassword = _execute(
        "SELECT rolcanlogin, rolpassword FROM pg_authid WHERE rolname = %s", [app_user]
    )
    assert rolcanlogin is True
    assert rolpassword is None
    assert _execute("SELECT pg_has_role(%s, %s, 'MEMBER')", [app_user, RDS_IAM_ROLE])[0]
    table = "accounts_user"
    for privilege in ["SELECT", "INSERT", "UPDATE", "DELETE"]:
        assert _privilege("has_table_privilege", app_user, table, privilege)
    assert not _privilege("has_table_privilege", app_user, table, "TRUNCATE")
    assert not _privilege("has_schema_privilege", app_user, "public", "CREATE")


@pytest.mark.django_db
@pytest.mark.usefixtures("rds_iam_role")
def test_grant_app_db_user_covers_tables_created_later(app_user):
    call_command("grant_app_db_user", username=app_user)
    _execute("CREATE TABLE test_later (id serial PRIMARY KEY)")

    assert _privilege("has_table_privilege", app_user, "test_later", "INSERT")
    assert _privilege("has_sequence_privilege", app_user, "test_later_id_seq", "USAGE")


@pytest.mark.django_db
@pytest.mark.usefixtures("rds_iam_role")
def test_grant_app_db_user_is_idempotent(app_user, capsys):
    call_command("grant_app_db_user", username=app_user)
    call_command("grant_app_db_user", username=app_user)

    assert "確かめ" in capsys.readouterr().out


@pytest.mark.django_db
@pytest.mark.usefixtures("rds_iam_role")
def test_grant_app_db_user_enables_login_of_existing_role(app_user):
    _execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(app_user)))

    call_command("grant_app_db_user", username=app_user)

    assert _execute("SELECT rolcanlogin FROM pg_roles WHERE rolname = %s", [app_user])[0]


@pytest.mark.django_db
@pytest.mark.usefixtures("rds_iam_role")
def test_grant_app_db_user_reads_env(app_user, monkeypatch):
    monkeypatch.setenv("DB_APP_USER", app_user)

    call_command("grant_app_db_user")

    assert _execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [app_user]) is not None


@pytest.mark.django_db
def test_grant_app_db_user_requires_username(monkeypatch):
    monkeypatch.delenv("DB_APP_USER", raising=False)

    with pytest.raises(CommandError, match="DB_APP_USER"):
        call_command("grant_app_db_user")


@pytest.mark.django_db
@pytest.mark.usefixtures("rds_iam_role")
def test_grant_app_db_user_refuses_current_user():
    current_user = _execute("SELECT current_user")[0]

    with pytest.raises(CommandError, match="動かしている利用者"):
        call_command("grant_app_db_user", username=current_user)


@pytest.mark.django_db
def test_grant_app_db_user_requires_rds_iam_role(app_user):
    if _execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [RDS_IAM_ROLE]) is not None:
        pytest.skip("接続先の PostgreSQL に rds_iam がある")

    with pytest.raises(CommandError, match=RDS_IAM_ROLE):
        call_command("grant_app_db_user", username=app_user)
