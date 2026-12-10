import http.server
import json
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field

import boto3
import pytest
from botocore.stub import Stubber

import handler
import results

SECRET_ID = "rc-internal-token-test"
TOKEN = "test-internal-token"
PATH = "/api/internal/attachments/results/"
ATTACHMENT_ID = "6f1c2f7e-3f0c-4f43-9b7e-0c6a0d3c1f10"


@dataclass
class FakeApi:
    """POST を受けて、受けた内容を残し、決めた番号を返す API。"""

    url: str
    status: int = 200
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


def test_handler_posts_results_with_token(api, secrets, monkeypatch):
    monkeypatch.setenv("RESULTS_API_URL", api.url)
    add_secret_response(secrets)
    event = {
        "message_id": 3,
        "results": [{"id": ATTACHMENT_ID, "status": "ready", "display_status": "ready"}],
    }

    result = handler.handler(event, None)

    assert result == {"status_code": 200}
    [request] = api.requests
    assert request["path"] == PATH
    assert request["headers"]["X-Internal-Token"] == TOKEN
    assert request["headers"]["Content-Type"] == "application/json"
    assert request["body"] == event


def test_token_is_read_from_secrets_manager_once(api, secrets, monkeypatch):
    monkeypatch.setenv("RESULTS_API_URL", api.url)
    add_secret_response(secrets)
    event = {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "display_status": "failed"}]}

    handler.handler(event, None)
    handler.handler(event, None)

    assert [request["headers"]["X-Internal-Token"] for request in api.requests] == [TOKEN, TOKEN]


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (403, results.ResultRejectedError),
        (400, results.ResultRejectedError),
        (502, results.ResultApiUnavailableError),
        (503, results.ResultApiUnavailableError),
    ],
)
def test_error_response_raises(api, secrets, monkeypatch, status, error):
    monkeypatch.setenv("RESULTS_API_URL", api.url)
    add_secret_response(secrets)
    api.status = status

    with pytest.raises(error):
        handler.handler(
            {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "status": "failed"}]}, None
        )


def test_unreachable_api_raises_unavailable(secrets, monkeypatch):
    # 待ち受けていないポート
    server = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
    port = server.server_address[1]
    server.server_close()
    monkeypatch.setenv("RESULTS_API_URL", f"http://127.0.0.1:{port}{PATH}")
    add_secret_response(secrets)

    with pytest.raises(results.ResultApiUnavailableError):
        handler.handler(
            {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "status": "failed"}]}, None
        )


@pytest.mark.parametrize(
    "event",
    [
        pytest.param({"results": [{"id": ATTACHMENT_ID, "status": "ready"}]}, id="no-message-id"),
        pytest.param(
            {"message_id": "3", "results": [{"id": ATTACHMENT_ID, "status": "ready"}]},
            id="str-message-id",
        ),
        pytest.param(
            {"message_id": True, "results": [{"id": ATTACHMENT_ID, "status": "ready"}]},
            id="bool-message-id",
        ),
        pytest.param({"message_id": 3, "results": []}, id="empty-results"),
        pytest.param({"message_id": 3, "results": [{"status": "ready"}]}, id="no-id"),
        pytest.param({"message_id": 3, "results": [{"id": ATTACHMENT_ID}]}, id="no-status"),
        pytest.param(
            {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "status": "processing"}]},
            id="bad-status",
        ),
        pytest.param(
            {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "display_status": "none"}]},
            id="bad-display-status",
        ),
    ],
)
def test_invalid_event_is_rejected_before_calling_api(event):
    with pytest.raises(results.InvalidResultError):
        results.build_payload(event)


def test_unknown_keys_are_not_sent():
    payload = results.build_payload(
        {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "status": "ready", "extra": 1}], "x": 1}
    )

    assert payload == {"message_id": 3, "results": [{"id": ATTACHMENT_ID, "status": "ready"}]}
