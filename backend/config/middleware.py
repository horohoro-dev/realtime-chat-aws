from collections.abc import Callable

from django.http import HttpRequest, HttpResponse, JsonResponse

HEALTH_CHECK_PATH = "/api/health/"


class HealthCheckMiddleware:
    """ロードバランサーのヘルスチェックに、DB に触らずに 200 を返す。

    ALB のヘルスチェックは http で届き、Host ヘッダーはタスクの IP アドレスになる。
    HTTPS へのリダイレクト（SecurityMiddleware）と ALLOWED_HOSTS の検査（CommonMiddleware）より
    前で応答するので、MIDDLEWARE の先頭に置く。
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path == HEALTH_CHECK_PATH and request.method in {"GET", "HEAD"}:
            return JsonResponse({"status": "ok"})
        return self.get_response(request)
