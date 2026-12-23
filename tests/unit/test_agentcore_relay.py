"""The Lambda relay in front of the AgentCore runtime, with fake AWS clients."""

import base64
import hashlib
import hmac
import importlib.util
import io
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

RELAY = Path(__file__).resolve().parents[2] / "deploy" / "agentcore" / "lambda" / "relay.py"
SECRET = "test-signing-secret"


class FakeAWS:
    def __init__(self):
        self.sent, self.invoked, self.visibility, self.fail = [], [], [], False

    def get_secret_value(self, SecretId):
        return {"SecretString": SECRET + "\n"}

    def send_message(self, **kw):
        self.sent.append(kw)

    def change_message_visibility(self, **kw):
        self.visibility.append(kw)

    def invoke_agent_runtime(self, **kw):
        self.invoked.append(kw)
        if self.fail:
            raise RuntimeError("424")
        return {"response": io.BytesIO(b'{"status": "done"}')}


@pytest.fixture
def relay(monkeypatch):
    # Lambda supplies boto3; the test environment doesn't install it.
    aws = FakeAWS()
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=lambda name, **kw: aws))
    monkeypatch.setitem(sys.modules, "botocore", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "botocore.config", SimpleNamespace(Config=lambda **kw: kw))
    for k, v in {"SLACK_SIGNING_SECRET_ARN": "arn:sig", "QUEUE_URL": "q", "RUNTIME_ARN": "arn:rt", "SESSION_ID": "s" * 33}.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("relay", RELAY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.aws = aws
    return module


def request(body, content_type="application/json", secret=SECRET, age=0, b64=False):
    ts = str(int(time.time()) - age)
    sig = "v0=" + hmac.new(secret.encode(), f"v0:{ts}:{body}".encode(), hashlib.sha256).hexdigest()
    return {
        "headers": {"X-Slack-Request-Timestamp": ts, "x-slack-signature": sig, "content-type": content_type},
        "body": base64.b64encode(body.encode()).decode() if b64 else body,
        "isBase64Encoded": b64,
    }


def test_a_signed_event_is_queued_with_what_the_runtime_needs_to_check_it(relay):
    ev = request('{"type": "event_callback", "event_id": "Ev1"}')
    assert relay.receive(ev, None)["statusCode"] == 200
    (m,) = relay.aws.sent
    q = json.loads(m["MessageBody"])
    assert q["body"] == ev["body"] and q["signature"] == ev["headers"]["x-slack-signature"]
    assert m["MessageGroupId"] == "helpdesk"


def test_slack_retries_share_a_deduplication_id(relay):
    for retry in (0, 1):
        relay.receive(request(json.dumps({"type": "event_callback", "event_id": "Ev1", "retry": retry})), None)
    a, b = relay.aws.sent
    assert a["MessageDeduplicationId"] == b["MessageDeduplicationId"]


def test_button_clicks_arrive_base64_encoded(relay):
    ev = request("payload=%7B%7D", "application/x-www-form-urlencoded", b64=True)
    assert relay.receive(ev, None) == {"statusCode": 200, "body": ""}
    assert json.loads(relay.aws.sent[0]["MessageBody"])["body"] == "payload=%7B%7D"


def test_url_verification_is_answered_and_not_queued(relay):
    r = relay.receive(request('{"type": "url_verification", "challenge": "abc"}'), None)
    assert json.loads(r["body"]) == {"challenge": "abc"} and relay.aws.sent == []


@pytest.mark.parametrize("kw", [{"secret": "wrong"}, {"age": 301}])
def test_unsigned_or_stale_requests_are_refused(relay, kw):
    assert relay.receive(request("{}", **kw), None)["statusCode"] == 401
    assert relay.receive({"body": "{}"}, None)["statusCode"] == 401
    assert relay.aws.sent == []


def test_a_corrected_signing_secret_is_picked_up_without_a_redeploy(relay, monkeypatch):
    assert relay.receive(request("{}"), None)["statusCode"] == 200
    monkeypatch.setattr(relay.aws, "get_secret_value", lambda SecretId: {"SecretString": "rotated"})
    assert relay.receive(request("{}", secret="rotated"), None)["statusCode"] == 401  # still cached
    monkeypatch.setattr(relay, "_secret", (time.time() - relay.SECRET_TTL_S - 1, SECRET))
    assert relay.receive(request("{}", secret="rotated"), None)["statusCode"] == 200


RECORD = {"messageId": "m1", "receiptHandle": "h", "body": '{"body": "b"}', "attributes": {"ApproximateReceiveCount": "2"}}


def test_delivery_always_uses_the_one_session(relay):
    relay.deliver({"Records": [RECORD]}, None)
    (call,) = relay.aws.invoked
    assert call["runtimeSessionId"] == "s" * 33 and json.loads(call["payload"]) == {"slack": {"body": "b"}}


def test_a_failed_delivery_goes_back_to_the_queue_soon(relay):
    relay.aws.fail = True
    with pytest.raises(RuntimeError):
        relay.deliver({"Records": [RECORD]}, None)
    assert relay.aws.visibility == [{"QueueUrl": "q", "ReceiptHandle": "h", "VisibilityTimeout": 40}]
