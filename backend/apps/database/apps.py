from django.apps import AppConfig


class DatabaseConfig(AppConfig):
    """DB への接続（IAM 認証の DB バックエンド）と、DB の利用者の権限を管理するコマンドを持つ。"""

    name = "apps.database"
