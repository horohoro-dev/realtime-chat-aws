"""GuardDuty の S3 のマルウェア検査の結果のイベントから、API の内部向けの入口
（POST /api/internal/attachments/scan-results/）に送る本文を作り、送る。

受けるイベント（EventBridge、detail-type は GuardDuty Malware Protection Object Scan Result）：
{"detail": {"s3ObjectDetails": {"bucketName": "...", "objectKey": "attachments/1/<添付の id>"},
            "scanResultDetails": {"scanResultStatus": "NO_THREATS_FOUND"}}}
送る本文：{"key": "attachments/1/<添付の id>", "scan_status": "NO_THREATS_FOUND"}
"""

import json
from typing import Any

import urllib3

SCAN_STATUSES = frozenset(
    {"NO_THREATS_FOUND", "THREATS_FOUND", "UNSUPPORTED", "ACCESS_DENIED", "FAILED"}
)
TIMEOUT = urllib3.Timeout(connect=5, read=10)

# HTTP の応答の番号の範囲
_SUCCESS = range(200, 300)
_CLIENT_ERROR = range(400, 500)


class InvalidEventError(Exception):
    """イベントの形が違う。再試行しても結果が変わらない。"""


class ScanResultRejectedError(Exception):
    """API が 4xx を返した。トークンか本文が違い、再試行しても結果が変わらない。"""


class ScanResultApiUnavailableError(Exception):
    """API に届かないか、API が 5xx を返した。

    API が止まっている時間帯にも起きるので、再試行する。
    """


def build_payload(event: dict[str, Any]) -> dict[str, str]:
    """イベントから、API に送る本文を作る。形が違えば InvalidEventError にする。"""
    detail = event.get("detail")
    if not isinstance(detail, dict):
        raise InvalidEventError("detail がない")
    object_details = detail.get("s3ObjectDetails")
    result_details = detail.get("scanResultDetails")
    if not isinstance(object_details, dict) or not isinstance(result_details, dict):
        raise InvalidEventError("s3ObjectDetails か scanResultDetails がない")
    key = object_details.get("objectKey")
    if not isinstance(key, str) or not key:
        raise InvalidEventError("objectKey がない")
    scan_status = result_details.get("scanResultStatus")
    if scan_status not in SCAN_STATUSES:
        raise InvalidEventError(f"scanResultStatus の値 {scan_status!r} は送れない")
    return {"key": key, "scan_status": scan_status}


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
        raise ScanResultApiUnavailableError("API に届かない") from error
    if response.status in _SUCCESS:
        return response.status
    if response.status in _CLIENT_ERROR:
        raise ScanResultRejectedError(f"API が {response.status} を返した")
    raise ScanResultApiUnavailableError(f"API が {response.status} を返した")
