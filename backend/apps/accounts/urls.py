from django.urls import path

from apps.accounts import views

urlpatterns = [
    # コールバックのパスは、Cognito のアプリのクライアントの callback_urls
    # （infra/stg/aws.tf）と合わせる
    path("login/", views.login, name="login"),
    path("login/callback/", views.login_callback, name="login-callback"),
    path("logout/", views.logout, name="logout"),
    path("me/", views.me, name="me"),
    path("me/avatar/", views.AvatarView.as_view(), name="me-avatar"),
    path(
        "me/avatar/<uuid:avatar_id>/complete/",
        views.AvatarCompleteView.as_view(),
        name="me-avatar-complete",
    ),
]
