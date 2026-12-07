"""添付の処理の結果を、API の内部向けの入口（POST /api/internal/attachments/results/）に送る。

送る本文：{"message_id": 1, "results": [{"id": "<添付の id>", "status": "ready"}]}
結果には status と display_status の片方か両方を入れる。
"""

import json
from typing import Any

import urllib3

STATUSES = frozenset({"ready", "infected", "failed"})
DISPLAY_STATUSES = frozenset({"ready", "failed"})
TIMEOUT = urllib3.Timeout(connect=5, read=10)

# HTTP の応答の番号の範囲
_SUCCESS = range(200, 300)
_CLIENT_ERROR = range(400, 500)


class InvalidResultError(Exception):
    """入力の結果の形が違う。再試行しても結果が変わらない。"""


class ResultRejectedError(Exception):
    """API が 4xx を返した。トークンか本文が違い、再試行しても結果が変わらない。"""


class ResultApiUnavailableError(Exception):
    """API に届かないか、API が 5xx を返した。

    API が止まっている時間帯にも起きるので、再試行する。
    """


def build_payload(event: dict[str, Any]) -> dict[str, Any]:
    """入力から、API に送る本文を作る。形が違えば InvalidResultError にする。"""
    message_id = event.get("message_id")
    results = event.get("results")
    if not isinstance(message_id, int) or isinstance(message_id, bool):
        raise InvalidResultError("message_id が整数でない")
    if not isinstance(results, list) or not results:
        raise InvalidResultError("results が空か、配列でない")
    return {"message_id": message_id, "results": [_build_result(result) for result in results]}


def _build_result(result: object) -> dict[str, str]:
    if not isinstance(result, dict) or not isinstance(result.get("id"), str):
        raise InvalidResultError("結果に添付の id がない")
    built = {"id": result["id"]}
    for key, allowed in (("status", STATUSES), ("display_status", DISPLAY_STATUSES)):
        if key not in result:
            continue
        if result[key] not in allowed:
            raise InvalidResultError(f"{key} の値 {result[key]!r} は送れない")
        built[key] = result[key]
    if len(built) == 1:
        raise InvalidResultError("結果に status も display_status もない")
    return built


def send(url: str, token: str, payload: dict[str, Any], http: urllib3.PoolManager) -> int:
    """本文を API に送り、応答の番号を返す。2xx 以外は例外にする。"""
    try:
        response = http.request(
            "POST",
            url,
            body=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", "X-Internal-Token": token},
            timeout=TIMEOUT,
            retries=False,
        )
    except urllib3.exceptions.HTTPError as error:
        raise ResultApiUnavailableError("API に届かない") from error
    if response.status in _SUCCESS:
        return response.status
    if response.status in _CLIENT_ERROR:
        raise ResultRejectedError(f"API が {response.status} を返した")
    raise ResultApiUnavailableError(f"API が {response.status} を返した")
