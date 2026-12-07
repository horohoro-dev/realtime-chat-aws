"""Step Functions から呼ばれ、添付の処理の結果を API の内部向けの入口に送る Lambda。

入力：{"message_id": 1, "results": [{"id": "<添付の id>", "status": "ready"}]}
出力：{"status_code": <API の応答の番号>}

環境変数
- RESULTS_API_URL：POST /api/internal/attachments/results/ の URL
- INTERNAL_TOKEN_SECRET_ID：X-Internal-Token の値を置いた Secrets Manager のシークレットの
  名前か ARN。値は文字列のまま置く（JSON にしない）
"""

import functools
import os
from typing import Any

import boto3
import urllib3

import results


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
    payload = results.build_payload(event)
    status = results.send(os.environ["RESULTS_API_URL"], internal_token(), payload, http_pool())
    return {"status_code": status}
