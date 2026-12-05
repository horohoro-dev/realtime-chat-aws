from rest_framework.permissions import BasePermission


class HasChosenUsername(BasePermission):
    """利用者名を決めた利用者だけを通す。IsAuthenticated の後に置く。

    決める前の利用者名は Cognito の sub なので、ほかの利用者に見える API では使わせない。
    """

    message = "利用者名を決めてから使ってください。"

    def has_permission(self, request, _view) -> bool:
        return bool(request.user and request.user.is_authenticated and request.user.username_chosen)
