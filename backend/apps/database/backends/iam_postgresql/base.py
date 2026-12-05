"""RDS の IAM 認証で PostgreSQL に接続する DB バックエンド。

接続するたびに、AWS の認証情報（ECS ではタスクロール）から認証トークンを作り、パスワードの
代わりに渡す。トークンは作ってから15分で切れるが、確立した接続はその後も使える。

DATABASES の設定：
- ENGINE：apps.database.backends.iam_postgresql
- HOST、PORT、NAME、USER：通常の PostgreSQL と同じ。PASSWORD は使わない
- AWS_REGION：RDS のリージョン
- OPTIONS の sslmode は require 以上にする。RDS は TLS のない IAM 認証の接続を受け付けない
"""

from typing import Any

import boto3
from django.core.exceptions import ImproperlyConfigured
from django.db.backends.postgresql import base


def generate_auth_token(*, host: str, port: int, user: str, region: str) -> str:
    client = boto3.client("rds", region_name=region)
    return client.generate_db_auth_token(DBHostname=host, Port=port, DBUsername=user, Region=region)


class DatabaseWrapper(base.DatabaseWrapper):
    def get_connection_params(self) -> dict[str, Any]:
        params = super().get_connection_params()
        settings_dict = self.settings_dict
        missing = [key for key in ("HOST", "USER", "AWS_REGION") if not settings_dict.get(key)]
        if missing:
            msg = f"IAM 認証の DB の設定に {', '.join(missing)} がありません"
            raise ImproperlyConfigured(msg)
        params["password"] = generate_auth_token(
            host=settings_dict["HOST"],
            port=int(settings_dict.get("PORT") or 5432),
            user=settings_dict["USER"],
            region=settings_dict["AWS_REGION"],
        )
        return params
