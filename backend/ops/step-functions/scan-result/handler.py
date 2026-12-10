"""GuardDuty の S3 のマルウェア検査の結果を、API の内部向けの入口に送る Lambda。

EventBridge のルールが、非同期で呼ぶ。

入力：EventBridge のイベント（detail-type は GuardDuty Malware Protection Object Scan Result）
出力：{"status_code": <API の応答の番号>}
例外を投げると、Lambda の非同期呼び出しの再試行で、同じイベントでもう一度呼ばれる。

環境変数
- SCAN_RESULTS_API_URL：POST /api/internal/attachments/scan-results/ の URL
- INTERNAL_TOKEN_SECRET_ID：X-Internal-Token の値を置いた Secrets Manager のシークレットの
  名前か ARN。値は文字列のまま置く（JSON にしない）
"""

import functools
import os
from typing import Any

import boto3
import urllib3

import scan_results


@functools.cache
def secrets_client() -> Any:
    return boto3.client("secretsmanager")


@functools.cache
def http_pool() -> urllib3.PoolManager:
    return urllib3.PoolManager()


@functools.cache
def internal_token() -> str:
    """トークンは、実行環境が続く間はキャッシュし、呼び出しのたびに Secrets Manager を読まない。"""
    secret = secrets_client().get_secret_value(SecretId=os.environ["INTERNAL_TOKEN_SECRET_ID"])
    return secret["SecretString"]


def handler(event: dict[str, Any], _context: object) -> dict[str, int]:
    payload = scan_results.build_payload(event)
    status = scan_results.send(
        os.environ["SCAN_RESULTS_API_URL"], internal_token(), payload, http_pool()
    )
    return {"status_code": status}
