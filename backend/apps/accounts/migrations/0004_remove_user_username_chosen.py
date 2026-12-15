from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0003_user_display_name"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="user",
            name="username_chosen",
        ),
    ]
