"""The AgentCore adapter over real HTTP, with the real Slack Bolt app and a stub Slack API.
No AWS, no model: requests are signed as Slack signs them and posted to /invocations."""

import hashlib
import hmac
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode
from urllib.request import Request, urlopen

import pytest
from slack_sdk import WebClient
from support import HR, ScriptedModel, final, say

import helpdesk.adapters.slack as slack
from helpdesk.adapters import agentcore
from helpdesk.config import load_settings
from helpdesk.pipeline import Helpdesk

SECRET = "test-signing-secret"
TITLE_REQUEST = "Please update Marcus Kim's title to Staff Engineer"


def serve(server):
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


@pytest.fixture
def slack_api():
    """Answers every Slack Web API call with ok and records it. Set .down to fail them."""

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
            is_json = self.headers.get("Content-Type", "").startswith("application/json")
            args = json.loads(raw) if is_json else dict(parse_qsl(raw))
            method = self.path.rsplit("/", 1)[-1]
            server.calls.append((method, args))
            ok = method == "auth.test" or not server.down
            out = {"ok": ok, "error": "fatal_error", "user_id": "U_BOT", "bot_id": "B_BOT", "channel": {"id": "D1"}}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.calls, server.down = [], False
    server.url = serve(server)
    server.posts = lambda channel: [a for m, a in server.calls if m == "chat.postMessage" and a["channel"] == channel]
    yield server
    server.shutdown()


@pytest.fixture
def start(db_url, monkeypatch, slack_api):
    """Start a runtime; call it again for a new microVM over the same database."""
    for k, v in {
        "SLACK_SIGNING_SECRET": SECRET,
        "SLACK_BOT_TOKEN": "xoxb-1-test",
        "SLACK_HELPDESK_CHANNEL": "CHELP",
        "SLACK_APPROVALS_CHANNEL": "CAPPR",
        "SLACK_USER_MAP": f"UREQ:E1026,UHR:{HR},UOTHER:E1010",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SLACK_APP_TOKEN", raising=False)  # not needed without Socket Mode
    monkeypatch.delenv("HELPDESK_SECRET_ARN", raising=False)
    monkeypatch.delenv("SLACK_SIGNING_SECRET_ARN", raising=False)
    s = load_settings(
        dry_run=True, database_url=db_url, master_sheet="master", tickets_repo="acme/helpdesk", hr_approver=HR
    )
    monkeypatch.setattr("helpdesk.config.load_settings", lambda: s)
    monkeypatch.setattr(slack, "load_settings", lambda: s)
    monkeypatch.setattr("helpdesk.llm.Claude.check", lambda self: None)
    model = ScriptedModel()

    def helpdesk(settings, store):
        hd = Helpdesk(settings, store, use_cache=False)
        hd.llm = hd.gw.llm = model
        return hd

    monkeypatch.setattr(slack, "Helpdesk", helpdesk)
    servers = []

    def _start():
        rt = agentcore.Runtime(client=WebClient("xoxb-1-test", base_url=slack_api.url + "/api/"))
        server = agentcore.make_server(rt, "127.0.0.1", 0)
        servers.append(server)
        rt.url, rt.model = serve(server), model
        return rt

    yield _start
    for server in servers:
        server.shutdown()


def post(url, payload):
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    try:
        with urlopen(Request(url + "/invocations", data, {"Content-Type": "application/json"}), timeout=20) as r:
            return r.status, json.load(r)
    except HTTPError as e:
        return e.code, json.load(e)


def signed(body, content_type="application/json", secret=SECRET, at=None):
    ts = str(int(at or time.time()))
    sig = "v0=" + hmac.new(secret.encode(), f"v0:{ts}:{body}".encode(), hashlib.sha256).hexdigest()
    return {"slack": {"timestamp": ts, "signature": sig, "content_type": content_type, "body": body}}


def message(text=TITLE_REQUEST, event_id="Ev1", **event):
    event = {"type": "message", "channel": "CHELP", "user": "UREQ", "ts": "1700000000.0001", "text": text, **event}
    return json.dumps({"type": "event_callback", "team_id": "T1", "event_id": event_id, "event": event})


def click(card, user, action="approve"):
    blocks = json.loads(card["blocks"]) if isinstance(card["blocks"], str) else card["blocks"]
    payload = {
        "type": "block_actions",
        "team": {"id": "T1"},
        "user": {"id": user},
        "actions": [{"type": "button", "action_id": action, "block_id": "decision", "value": blocks[1]["elements"][0]["value"]}],
        "channel": {"id": "CAPPR"},
        "message": {"ts": "9.0", "text": card["text"], "blocks": blocks},
    }
    return signed(urlencode({"payload": json.dumps(payload)}), "application/x-www-form-urlencoded")


def test_ping_answers_before_anything_is_loaded(start):
    rt = start()
    with urlopen(rt.url + "/ping", timeout=5) as r:
        assert r.status == 200 and json.load(r) == {"status": "Healthy"}
    assert rt.app is None and rt.store is None  # AgentCore takes its snapshot here


def test_a_request_and_its_approval_survive_a_new_microvm(start, slack_api):
    rt = start()
    assert post(rt.url, signed(message())) == (200, {"status": "done"})
    (card,) = slack_api.posts("CAPPR")  # posted before /invocations answered

    rt = start()  # the session idled out: new process, same database
    assert post(rt.url, click(card, "UOTHER"))[0] == 200
    assert [m for m, _ in slack_api.calls].count("chat.postEphemeral") == 1  # refused: not the approver

    rt.model.messages = [say("Approved."), final("answered", "Your title change was approved and made.")]
    assert post(rt.url, click(card, "UHR")) == (200, {"status": "done"})
    assert rt.store.list_approvals(None)[0]["status"] == "executed"
    assert "approved" in slack_api.posts("D1")[-1]["text"]


def test_a_redelivered_request_is_not_handled_twice(start, slack_api):
    assert post(start().url, signed(message()))[1] == {"status": "done"}
    again = signed(message(), at=time.time() - 60)  # Slack's own retry: same event, new signature
    assert post(start().url, again) == (200, {"status": "duplicate"})
    assert len(slack_api.posts("CAPPR")) == 1


def test_a_request_that_failed_midway_is_reported_and_never_repeated(start, slack_api):
    rt = start()
    slack_api.down = True
    status, body = post(rt.url, signed(message()))
    assert status == 500 and "failed" in body["error"]
    slack_api.down = False
    status, body = post(rt.url, signed(message()))
    assert status == 500 and "not repeated" in body["error"]
    assert len(rt.store.list_approvals(None)) == 1


def test_a_request_cut_off_by_a_crash_is_not_repeated(start):
    rt = start()
    assert post(rt.url, signed(message(event_id="Ev0", bot_id="B9")))[0] == 200  # opens the store
    rt.store.claim_delivery("Ev1")  # as the lost microVM left it
    status, body = post(start().url, signed(message()))
    assert status == 500 and "started earlier" in body["error"]


@pytest.mark.parametrize(
    "req",
    [
        signed(message(), secret="someone-else"),
        signed(message(), at=time.time() - agentcore.MAX_AGE_S - 60),
        {"slack": {**signed(message())["slack"], "body": message(user="UHR")}},
        {"slack": {"body": message()}},
    ],
    ids=["wrong secret", "too old", "sender changed after signing", "unsigned"],
)
def test_only_requests_signed_by_slack_are_handled(start, slack_api, req):
    rt = start()
    assert post(rt.url, req)[0] == 403
    assert rt.app is None and slack_api.calls == []


def test_no_signing_secret_means_nothing_is_accepted(start, monkeypatch):
    monkeypatch.setenv("SLACK_SIGNING_SECRET", "")
    assert post(start().url, signed(message(), secret=""))[0] == 403


def test_events_without_a_handler_are_finished_not_retried(start):
    joined = json.dumps({"type": "event_callback", "event_id": "Ev7", "event": {"type": "team_join"}})
    assert post(start().url, signed(joined)) == (200, {"status": "done"})


def test_bad_payloads_are_rejected(start):
    url = start().url
    for payload in (b"not json", b"[]", {}, {"prompt": "act as E1005"}):
        assert post(url, payload)[0] == 400


def test_check_names_what_is_missing_without_values(start, monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "secret-value-123")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "")
    status, body = post(start().url, {"action": "check"})
    assert status == 200 and body["ok"] is False and body["mode"] == "dry run"
    assert any(m.startswith("SLACK_BOT_TOKEN") for m in body["missing"]["slack"])
    assert "secret-value-123" not in json.dumps(body) and SECRET not in json.dumps(body)


def test_a_dry_run_is_ready_without_composio(start, monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "")
    monkeypatch.setenv("SLACK_APPROVALS_CHANNEL", "C0APPR")
    body = post(start().url, {"action": "check"})[1]
    assert body["ok"] is True and "COMPOSIO_API_KEY" in body["missing"]["composio"]


def test_secrets_fill_the_environment_but_never_the_stack_settings(monkeypatch):
    import os

    env = "COMPOSIO_API_KEY=from-secret\nANTHROPIC_API_KEY=\nDRY_RUN=0\nLIVE_USERS=E1010\nAWS_PROFILE=dev\nDATABASE_URL=dev\nSHEET_A_ID=s1 # A\n"
    values = {"arn:env": env, "arn:sig": "sig\n"}

    class FakeSecrets:
        def get_secret_value(self, SecretId):
            return {"SecretString": values[SecretId]}

    monkeypatch.setattr(os, "environ", {"HELPDESK_SECRET_ARN": "arn:env", "SLACK_SIGNING_SECRET_ARN": "arn:sig"})
    agentcore.load_secrets(FakeSecrets())
    got = dict(os.environ)
    assert got["COMPOSIO_API_KEY"] == "from-secret" and got["SHEET_A_ID"] == "s1"
    assert got["SLACK_SIGNING_SECRET"] == "sig"
    assert not {"DRY_RUN", "LIVE_USERS", "AWS_PROFILE", "DATABASE_URL", "ANTHROPIC_API_KEY"} & set(got)
