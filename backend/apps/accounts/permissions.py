from rest_framework.permissions import BasePermission


class HasDisplayName(BasePermission):
    """表示名を決めた利用者だけを通す。IsAuthenticated の後に置く。"""

    message = "表示名を決めてから使ってください。"

    def has_permission(self, request, _view) -> bool:
        return bool(request.user and request.user.is_authenticated and request.user.display_name)
