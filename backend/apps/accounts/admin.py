from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.accounts.models import User


@admin.register(User)
class AccountUserAdmin(UserAdmin):
    fieldsets = (
        *UserAdmin.fieldsets,
        ("Cognito", {"fields": ("cognito_sub", "display_name")}),
    )
    list_display = (*UserAdmin.list_display, "display_name")
