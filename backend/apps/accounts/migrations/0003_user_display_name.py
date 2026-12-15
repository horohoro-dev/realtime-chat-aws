import secrets

from django.db import migrations, models

# apps.accounts.public_id と同じ決まり。マイグレーションはアプリのコードを読み込まない
PUBLIC_ID_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
PUBLIC_ID_LENGTH = 8
DISPLAY_NAME_MAX_LENGTH = 30


def _new_public_id(used: set[str]) -> str:
    while True:
        candidate = "".join(secrets.choice(PUBLIC_ID_ALPHABET) for _ in range(PUBLIC_ID_LENGTH))
        if candidate not in used:
            used.add(candidate)
            return candidate


def transfer_names(apps, _schema_editor):
    """利用者名を表示名に写し、Cognito の利用者には新しい ID を振る。

    - username_chosen が True の利用者と、cognito_sub が空の利用者は、username の先頭30文字を
      display_name にする
    - cognito_sub が空でない利用者は、username を新しい ID にする。cognito_sub が空の利用者の
      username はそのまま ID になる
    """
    user_model = apps.get_model("accounts", "User")
    used = set(user_model.objects.values_list("username", flat=True))
    for user in user_model.objects.order_by("pk"):
        from_cognito = bool(user.cognito_sub)
        if user.username_chosen or not from_cognito:
            user.display_name = user.username[:DISPLAY_NAME_MAX_LENGTH]
        if from_cognito:
            user.username = _new_public_id(used)
        user.save(update_fields=["display_name", "username"])


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0002_user_cognito_sub_username_chosen"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="display_name",
            field=models.CharField(blank=True, db_default="", default="", max_length=30),
        ),
        # display_name を username に戻すと ID とぶつかりうるので、逆向きには戻せない
        migrations.RunPython(transfer_names),
    ]
