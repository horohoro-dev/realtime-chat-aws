from django.contrib.auth.models import AbstractUser
from django.db import models

DISPLAY_NAME_MAX_LENGTH = 30


class User(AbstractUser):
    """username には利用者の ID が入る。API では public_id という名前で返す。"""

    # Cognito の利用者の ID（ID トークンの sub）。Cognito を使わずに作った利用者は空
    cognito_sub = models.CharField(max_length=255, unique=True, null=True, blank=True)
    # 画面に出す名前。ほかの利用者と同じでもよい。空の間は表示名をまだ決めていない。
    # db_default は、この列を知らない版のタスクが利用者を作るときに使われる
    display_name = models.CharField(
        max_length=DISPLAY_NAME_MAX_LENGTH, blank=True, default="", db_default=""
    )
    # アプリは使わない。デプロイはマイグレーションの後にタスクを入れ替えるので、
    # 入れ替え前のタスクと戻し先のタスク定義がこの列を読む。
    # 列を消すのは、この列を読まない版だけが動くようになってから
    username_chosen = models.BooleanField(default=True)
