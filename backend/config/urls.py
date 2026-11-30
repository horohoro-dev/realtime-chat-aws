from django.conf import settings
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("api/", include("apps.accounts.urls")),
    path("api/", include("apps.rooms.urls")),
]

if settings.DEV_LOGIN_ENABLED:
    urlpatterns = [
        path("admin/", admin.site.urls),
        path("api/auth/", include("rest_framework.urls")),
        *urlpatterns,
    ]
