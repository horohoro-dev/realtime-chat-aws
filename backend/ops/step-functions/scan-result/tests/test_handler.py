import copy
import http.server
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field

import boto3
import pytest
from botocore.stub import Stubber

import handler
import scan_results

SECRET_ID = "rc-internal-token-test"
TOKEN = "test-internal-token"
PATH = "/api/internal/attachments/scan-results/"
KEY = "attachments/3/6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10"

# GuardDuty ユーザーガイドの「Monitoring S3 object scans with Amazon EventBridge」の
# S3 object scan result の例（NO_THREATS_FOUND）と同じ形。アカウントとバケットはテストの値
EVENT = {
    "version": "0",
    "id": "72c7d362-737a-6dce-fc78-9e27a0171419",
    "detail-type": "GuardDuty Malware Protection Object Scan Result",
    "source": "aws.guardduty",
    "account": "000000000000",
    "time": "2026-12-08T01:01:01Z",
    "region": "ap-northeast-1",
    "resources": [
        "arn:aws:guardduty:ap-northeast-1:000000000000:malware-protection-plan/b4c7f464ab3a4EXAMPLE"
    ],
    "detail": {
        "schemaVersion": "1.0",
        "scanStatus": "COMPLETED",
        "resourceType": "S3_OBJECT",
        "s3ObjectDetails": {
            "bucketName": "rc-attachments-test",
            "objectKey": KEY,
            "eTag": "0e9eeec810ad8b61d69112c15c2a5hb6",
            "versionId": None,
            "s3Throttled": False,
        },
        "scanResultDetails": {
            "scanResultStatus": "NO_THREATS_FOUND",
            "threats": None,
            "statusReasons": None,
        },
    },
}


def event_with(scan_status: str, scan_result_fields: dict | None = None) -> dict:
    event = copy.deepcopy(EVENT)
    event["detail"]["scanResultDetails"] = {
        **event["detail"]["scanResultDetails"],
        "scanResultStatus": scan_status,
        **(scan_result_fields or {}),
    }
    return event


@dataclass
class FakeApi:
    """POST を受けて、受けた内容を残し、決めた番号を返す API。"""

    url: str
    status: int = 204
    requests: list[dict] = field(default_factory=list)


@pytest.fixture
def api() -> Iterator[FakeApi]:
    fake = FakeApi(url="")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            fake.requests.append(
                {
                    "path": self.path,
                    "headers": dict(self.headers),
                    "body": json.loads(self.rfile.read(length)),
                }
            )
            self.send_response(fake.status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fake.url = f"http://127.0.0.1:{server.server_address[1]}{PATH}"
    yield fake
    server.shutdown()
    thread.join()


@pytest.fixture
def secrets(monkeypatch):
    # make test は、mk/aws.mk が export する AWS_PROFILE（手元にないプロファイル）を引き継ぐ
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    client = boto3.client(
        "secretsmanager",
        region_name="ap-northeast-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    monkeypatch.setattr(handler, "secrets_client", lambda: client)
    monkeypatch.setenv("INTERNAL_TOKEN_SECRET_ID", SECRET_ID)
    handler.internal_token.cache_clear()
    with Stubber(client) as stubber:
        yield stubber
        stubber.assert_no_pending_responses()
    handler.internal_token.cache_clear()


def add_secret_response(secrets: Stubber) -> None:
    secrets.add_response(
        "get_secret_value",
        {"Name": SECRET_ID, "SecretString": TOKEN},
        {"SecretId": SECRET_ID},
    )


def test_handler_posts_scan_result_with_token(api, secrets, monkeypatch):
    monkeypatch.setenv("SCAN_RESULTS_API_URL", api.url)
    add_secret_response(secrets)

    result = handler.handler(EVENT, None)

    assert result == {"status_code": 204}
    [request] = api.requests
    assert request["path"] == PATH
    assert request["headers"]["X-Internal-Token"] == TOKEN
    assert request["headers"]["Content-Type"] == "application/json"
    assert request["body"] == {"key": KEY, "scan_status": "NO_THREATS_FOUND"}


def test_token_is_read_from_secrets_manager_once(api, secrets, monkeypatch):
    monkeypatch.setenv("SCAN_RESULTS_API_URL", api.url)
    add_secret_response(secrets)

    handler.handler(EVENT, None)
    handler.handler(EVENT, None)

    assert [request["headers"]["X-Internal-Token"] for request in api.requests] == [TOKEN, TOKEN]


@pytest.mark.parametrize(
    ("event", "scan_status"),
    [
        pytest.param(
            event_with(
                "THREATS_FOUND",
                {"threats": [{"name": "EICAR-Test-File (not a virus)", "source": "AMAZON"}]},
            ),
            "THREATS_FOUND",
            id="threats-found",
        ),
        pytest.param(
            event_with("UNSUPPORTED", {"statusReasons": ["PASSWORD_PROTECTED"]}),
            "UNSUPPORTED",
            id="unsupported",
        ),
        pytest.param(
            event_with("ACCESS_DENIED", {"statusReasons": ["SSE_C_ENCRYPTED_OBJECT"]}),
            "ACCESS_DENIED",
            id="access-denied",
        ),
        pytest.param(event_with("FAILED"), "FAILED", id="failed"),
    ],
)
def test_build_payload_keeps_scan_status_other_than_no_threats(event, scan_status):
    assert scan_results.build_payload(event) == {"key": KEY, "scan_status": scan_status}


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (403, scan_results.ScanResultRejectedError),
        (400, scan_results.ScanResultRejectedError),
        (500, scan_results.ScanResultApiUnavailableError),
        (502, scan_results.ScanResultApiUnavailableError),
        (503, scan_results.ScanResultApiUnavailableError),
    ],
)
def test_error_response_raises(api, secrets, monkeypatch, status, error):
    monkeypatch.setenv("SCAN_RESULTS_API_URL", api.url)
    add_secret_response(secrets)
    api.status = status

    with pytest.raises(error):
        handler.handler(EVENT, None)


def test_unreachable_api_raises_unavailable(secrets, monkeypatch):
    # 待ち受けていないポート
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.server_close()
    monkeypatch.setenv("SCAN_RESULTS_API_URL", f"http://127.0.0.1:{port}{PATH}")
    add_secret_response(secrets)

    with pytest.raises(scan_results.ScanResultApiUnavailableError):
        handler.handler(EVENT, None)


def _without(path: tuple[str, ...]) -> dict:
    event = copy.deepcopy(EVENT)
    target = event
    for name in path[:-1]:
        target = target[name]
    del target[path[-1]]
    return event


@pytest.mark.parametrize(
    "event",
    [
        pytest.param(_without(("detail",)), id="no-detail"),
        pytest.param(_without(("detail", "s3ObjectDetails")), id="no-object-details"),
        pytest.param(_without(("detail", "scanResultDetails")), id="no-scan-result-details"),
        pytest.param(_without(("detail", "s3ObjectDetails", "objectKey")), id="no-object-key"),
        pytest.param(
            _without(("detail", "scanResultDetails", "scanResultStatus")), id="no-scan-status"
        ),
        pytest.param(event_with("COMPLETED"), id="unknown-scan-status"),
    ],
)
def test_invalid_event_is_rejected_before_calling_api(event):
    with pytest.raises(scan_results.InvalidEventError):
        scan_results.build_payload(event)
