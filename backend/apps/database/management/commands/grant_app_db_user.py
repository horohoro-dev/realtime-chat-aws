"""アプリが DB に接続するときの利用者を用意し、テーブルの読み書きの権限を付ける。

マイグレーションを適用する利用者（テーブルの所有者）で動かす。何度動かしてもよい。

- 利用者がいなければ、パスワードのない LOGIN のロールとして作る。いれば LOGIN を付け直す
- RDS の IAM 認証で接続できるよう、ロール rds_iam を付ける
- public スキーマのテーブルとシーケンスの読み書きを許す。この後にマイグレーションで
  作るテーブルとシーケンスにも、同じ権限が付く
- テーブルの作成、変更、削除は許さない
"""

import os
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import connection, transaction
from psycopg import sql

# RDS for PostgreSQL にあるロール。これを付けた利用者は、IAM 認証のトークンでだけ接続できる
RDS_IAM_ROLE = "rds_iam"

SCHEMA = "public"


def role_exists(cursor: Any, name: str) -> bool:
    cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name])
    return cursor.fetchone() is not None


def grant_app_db_user(username: str) -> bool:
    """利用者を用意して権限を付ける。利用者を作ったら True を返す。"""
    user = sql.Identifier(username)
    schema = sql.Identifier(SCHEMA)
    with transaction.atomic(), connection.cursor() as cursor:
        if not role_exists(cursor, RDS_IAM_ROLE):
            msg = f"ロール {RDS_IAM_ROLE} がありません。接続先が RDS か確かめてください"
            raise CommandError(msg)
        cursor.execute("SELECT current_user")
        if cursor.fetchone()[0] == username:
            msg = f"{username} は、このコマンドを動かしている利用者です"
            raise CommandError(msg)
        created = not role_exists(cursor, username)
        if created:
            cursor.execute(sql.SQL("CREATE ROLE {} LOGIN").format(user))
        statements = [
            sql.SQL("ALTER ROLE {} LOGIN").format(user),
            sql.SQL("GRANT {} TO {}").format(sql.Identifier(RDS_IAM_ROLE), user),
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(connection.settings_dict["NAME"]), user
            ),
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, user),
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {} TO {}").format(
                schema, user
            ),
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema, user),
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA {} "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(schema, user),
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT USAGE, SELECT ON SEQUENCES TO {}"
            ).format(schema, user),
        ]
        for statement in statements:
            cursor.execute(statement)
    return created


class Command(BaseCommand):
    help = "アプリが DB に接続する利用者を用意し、テーブルの読み書きの権限を付ける"

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--username",
            default=os.environ.get("DB_APP_USER", ""),
            help="利用者の名前。省略したときは環境変数 DB_APP_USER の値",
        )

    def handle(self, *_args: Any, **options: Any) -> None:
        username = options["username"].strip()
        if not username:
            msg = "利用者の名前を --username か環境変数 DB_APP_USER で渡してください"
            raise CommandError(msg)
        created = grant_app_db_user(username)
        action = "作り" if created else "確かめ"
        self.stdout.write(f"利用者 {username} を{action}、権限を付けました")
