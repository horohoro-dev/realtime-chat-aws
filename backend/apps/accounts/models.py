from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    # Cognito の利用者の ID（ID トークンの sub）。Cognito を使わずに作った利用者は空
    cognito_sub = models.CharField(max_length=255, unique=True, null=True, blank=True)
    # False の間は、username に仮の値（cognito_sub）が入っている。利用者が名前を決めると True になる
    username_chosen = models.BooleanField(default=True)
