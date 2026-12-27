"""Amazon Bedrock AgentCore Runtime adapter: the Slack bot behind AgentCore's HTTP contract.

  GET  /ping         health check
  POST /invocations  {"slack": {"timestamp", "signature", "content_type", "body"}}
                     one signed Slack request, forwarded by deploy/agentcore/lambda/relay.py
                     {"action": "check"}
                     name the settings still missing, never values

AgentCore starts compute on demand, so nothing here can hold a Socket Mode connection.
Slack posts to a relay instead, and the relay invokes one fixed runtime session. One
session is one microVM, so the helpdesk still runs as a single process. Its state is in
PostgreSQL (DATABASE_URL), which outlives the microVM.

Identity still comes from Slack alone: the signature is checked again here, so being
allowed to invoke the runtime is not enough to speak as an employee or an approver.

A delivery is claimed in the store before it is handled. The queue may deliver it again;
a finished one is then ignored, and one that stopped midway is refused rather than
repeated, because it may already have changed a record. It ends up in the dead-letter
queue for a person to look at.

Only the standard library is imported at the top. AgentCore snapshots the process once
/ping answers, before any session exists; secrets, connections and the database are opened
on the first request, and helpdesk.config reads the environment when it is imported.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO

log = logging.getLogger(__name__)

# How long after Slack signed it a request is still accepted: the queue's retention (one
# day) plus delivery. The relay applies Slack's own five minutes on arrival, and replays
# are stopped by the claim, not by this limit.
MAX_AGE_S = 25 * 3600

# Set on the runtime by the stack, never by the secret: a .env copied from a developer's
# machine must not turn on live runs, move the database or choose AWS credentials.
_STACK_SETTINGS = {"DRY_RUN", "LIVE_USERS", "MODEL_PROVIDERS", "BEDROCK_MODEL", "BEDROCK_REGION"}


def load_secrets(client=None) -> None:
    """Fill the environment from Secrets Manager. HELPDESK_SECRET_ARN holds a .env file;
    SLACK_SIGNING_SECRET_ARN holds the signing secret alone, so that the public relay can
    read it without also reading the Composio key. Unset ARNs are skipped (local runs)."""
    from dotenv import dotenv_values

    env_arn, signing_arn = os.environ.get("HELPDESK_SECRET_ARN"), os.environ.get("SLACK_SIGNING_SECRET_ARN")
    if not (env_arn or signing_arn):
        return
    if client is None:
        import boto3

        client = boto3.client("secretsmanager")
    if env_arn:
        text = client.get_secret_value(SecretId=env_arn)["SecretString"]
        for k, v in dotenv_values(stream=StringIO(text), interpolate=False).items():
            if v and k not in _STACK_SETTINGS and not k.startswith(("AWS_", "DATABASE_")):
                os.environ.setdefault(k, v)
    if signing_arn:
        os.environ["SLACK_SIGNING_SECRET"] = client.get_secret_value(SecretId=signing_arn)["SecretString"].strip()


def signature_ok(secret: str, timestamp: str, signature: str, body: str, now: float | None = None) -> bool:
    """Slack's v0 request signature, with MAX_AGE_S in place of its five minutes."""
    if not secret or not timestamp.isdecimal():
        return False
    if abs((time.time() if now is None else now) - int(timestamp)) > MAX_AGE_S:
        return False
    want = "v0=" + hmac.new(secret.encode(), f"v0:{timestamp}:{body}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(want.encode(), signature.encode())


def delivery_key(content_type: str, body: str) -> str:
    """The same for every copy of one Slack request. Slack signs its own retries afresh,
    so events go by event_id; a button click is never retried by Slack, so by its body."""
    if content_type.startswith("application/json"):
        event_id = json.loads(body).get("event_id")
        if event_id:
            return event_id
    return hashlib.sha256(body.encode()).hexdigest()


class Runtime:
    def __init__(self, **app_options):
        self.app_options = app_options  # extra slack_bolt.App arguments, for tests
        self.app = None
        self.store = None
        self.secrets_loaded = False
        self.lock = threading.Lock()  # one request at a time, as in Socket Mode

    def _load(self) -> None:
        if not self.secrets_loaded:
            load_secrets()
            self.secrets_loaded = True

    def _start(self) -> None:
        if self.app is not None:
            return
        from ..config import load_settings
        from ..store import Store
        from .slack import build_app, preflight

        preflight(socket_mode=False)
        s = load_settings()
        self.store = Store(s.database_url, s.database_auth)
        # process_before_response: dispatch() returns once the work is done, so AgentCore
        # sees the session as active throughout and a failure reaches the queue.
        # The signature is checked in slack(), with the queue's delay allowed for.
        self.app = build_app(process_before_response=True, request_verification_enabled=False, **self.app_options)

    def invoke(self, payload: dict) -> tuple[int, dict]:
        with self.lock:
            self._load()
            if payload.get("action") == "check":
                return 200, self.check()
            if isinstance(payload.get("slack"), dict):
                return self.slack(payload["slack"])
        return 400, {"error": 'expected {"slack": {...}} or {"action": "check"}'}

    def check(self) -> dict:
        from .. import db
        from ..config import ConfigError, load_settings

        s = load_settings()
        try:
            s.providers()
            model = []
        except ConfigError as e:
            model = [str(e)]
        try:
            db.check(s.database_url, s.database_auth)
            database = []
        except ConfigError as e:
            database = [str(e)]
        missing = {
            "model": model,
            "database": database,
            "composio": s.missing_for_live(include_live_users=False),
            "slack": s.missing_for_slack(socket_mode=False),
        }
        needed = dict(missing)
        if s.dry_run:  # nothing is sent to Composio, so its settings can wait
            del needed["composio"]
        elif not s.live_users:
            needed["live_users"] = missing["live_users"] = ["LIVE_USERS"]
        return {"ok": not any(needed.values()), "mode": "dry run" if s.dry_run else "live", "missing": missing}

    def slack(self, req: dict) -> tuple[int, dict]:
        timestamp, signature, content_type, body = (
            str(req.get(k) or "") for k in ("timestamp", "signature", "content_type", "body")
        )
        if not signature_ok(os.environ.get("SLACK_SIGNING_SECRET", ""), timestamp, signature, body):
            return 403, {"error": "invalid Slack signature"}
        self._start()
        from slack_bolt import BoltRequest

        key = delivery_key(content_type, body)
        earlier = self.store.claim_delivery(key)
        if earlier == "done":
            return 200, {"status": "duplicate"}
        if earlier:
            return 500, {"error": f"delivery {key} was {earlier} earlier and did not finish; not repeated"}
        r = self.app.dispatch(BoltRequest(body=body, headers={"content-type": content_type}))
        # Bolt answers 404 for events the bot has no handler for (edits, joins): nothing to do.
        ok = r.status < 500
        self.store.finish_delivery(key, "done" if ok else "failed")
        return (200, {"status": "done"}) if ok else (500, {"error": f"delivery {key} failed; see the runtime log"})


def make_server(runtime: Runtime, host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: dict) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            if self.path == "/ping":
                self._send(200, {"status": "Healthy"})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if self.path != "/invocations":
                return self._send(404, {"error": "not found"})
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = None
            if not isinstance(payload, dict):
                return self._send(400, {"error": "expected a JSON object"})
            try:
                status, body = runtime.invoke(payload)
            except Exception as e:
                # The log has the detail. The caller gets the type only: provider errors
                # can quote request content.
                log.exception("invocation failed")
                status, body = 500, {"error": type(e).__name__}
            self._send(status, body)

        def log_message(self, fmt: str, *args) -> None:
            log.debug(fmt, *args)

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    make_server(Runtime()).serve_forever()


if __name__ == "__main__":
    main()
