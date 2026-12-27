"""The helpdesk's PostgreSQL store: requests, outcomes, tool calls, approvals and an audit trail.

Policy 17: record every request with who asked, how it was screened, which tools ran,
who approved or rejected it, and the result.

Every statement here is fixed and parameterized. The tables are in migrations/, the roles
and their permissions in db.py: this role can add to the audit log but not change it.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from functools import partial
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Json, Jsonb
from psycopg_pool import ConnectionPool

from . import db

# Credentials that must never reach the audit log, even inside a provider error message.
_SECRET_RX = re.compile(
    r"\b(?:xox[abpr]-|xapp-|ya29\.|gh[opsu]_|ak_|sk-)[A-Za-z0-9._-]{8,}"
    r"|\b(?i:bearer|x-api-key|api[_-]?key|access[_-]?token|refresh[_-]?token)[\"':= ]+[A-Za-z0-9._-]{8,}"
)


def redact(text: str | None) -> str | None:
    """Mask anything that looks like a token or key, and the Composio key itself."""
    if not text:
        return text
    key = os.environ.get("COMPOSIO_API_KEY", "")
    if len(key) >= 8:
        text = text.replace(key, "[redacted]")
    return _SECRET_RX.sub("[redacted]", text)


_SECRET_KEY_RX = re.compile(r"(?i)^(?:authorization|x-api-key|api[_-]?key|(?:access|refresh)[_-]?token|password|secret)$")


def clean(value: Any) -> Any:
    """A copy safe to store: secrets masked, also when the field's name gives them away,
    and no NUL characters, which PostgreSQL text can't hold."""
    if isinstance(value, dict):
        return {
            k: "[redacted]" if isinstance(v, str) and v and _SECRET_KEY_RX.match(str(k)) else clean(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return redact(value.replace("\x00", "")) if isinstance(value, str) else value


_dumps = partial(json.dumps, default=str)


def _jsonb(value: Any) -> Jsonb:
    return Jsonb(clean(json.loads(_dumps(value))))


def _mask(value: Any) -> Any:
    """A copy with personal details masked, by the same rules as text sent to the model.
    Sheet IDs are kept: they are references, and can contain long runs of digits."""
    # Imported here because the gateway imports this module.
    from .gateway.redact import redact as mask_personal

    if isinstance(value, dict):
        return {k: v if k == "spreadsheet_id" else _mask(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask(v) for v in value]
    return mask_personal(value) if isinstance(value, str) else value


def _audit_jsonb(value: Any) -> Jsonb:
    """For the audit schema: no secrets and no personal details."""
    return Jsonb(_mask(clean(json.loads(_dumps(value)))))


def _verbatim(value: Any) -> Json:
    return Json(value, dumps=_dumps)


class Store:
    # Requests are handled one at a time, so a few connections are plenty. The pool is
    # here to replace a connection the server or an idle network path has dropped.
    POOL_MAX = 4

    def __init__(self, url: str, auth: str = "password"):
        db.check(url, auth)  # a clear message at once, instead of the pool's retries
        self.pool = ConnectionPool(
            url,
            kwargs=lambda: {**db.connect_args(url, auth), "row_factory": dict_row},
            min_size=1,
            max_size=self.POOL_MAX,
            timeout=10,
            check=ConnectionPool.check_connection,
            open=True,
        )

    def close(self) -> None:
        self.pool.close()

    def _run(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        """One statement in its own transaction."""
        params = tuple(p.replace("\x00", "") if isinstance(p, str) else p for p in params)
        with self.pool.connection() as c:
            cur = c.execute(sql, params)
            return cur.fetchall() if cur.description else []

    def _one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        rows = self._run(sql, params)
        return rows[0] if rows else None

    # ---- lifecycle -------------------------------------------------------
    def reset(self) -> None:
        """Empty everything but the model cache. Works only on the replay and demo
        databases: on the main one this role has no permission to."""
        self._run(
            "TRUNCATE helpdesk.requests, helpdesk.outcomes, helpdesk.approvals, helpdesk.agent_runs,"
            " helpdesk.deliveries, audit.tool_calls, audit.events"
        )

    # ---- audit -----------------------------------------------------------
    _EVENT = "INSERT INTO audit.events (request_id, approval_id, actor, event, detail) VALUES (%s, %s, %s, %s, %s)"

    def event(
        self,
        event: str,
        *,
        actor: str,
        request_id: str | None = None,
        approval_id: str | None = None,
        **detail: Any,
    ) -> None:
        self._run(self._EVENT, (request_id, approval_id, actor, event, _audit_jsonb(detail)))

    def save_request(self, env) -> None:
        self._run(
            "INSERT INTO helpdesk.requests"
            " (id, source, channel, employee_id, slack_handle, received_at, text, label)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (id) DO UPDATE SET source = EXCLUDED.source, channel = EXCLUDED.channel,"
            " employee_id = EXCLUDED.employee_id, slack_handle = EXCLUDED.slack_handle,"
            " received_at = EXCLUDED.received_at, text = EXCLUDED.text, label = EXCLUDED.label,"
            " created_at = now()",
            (
                env.request_id,
                env.source,
                env.channel,
                env.employee_id,
                env.slack_handle,
                env.received_at,
                env.text,
                Jsonb(env.label) if env.label else None,
            ),
        )

    def save_outcome(self, o) -> None:
        self._run(
            "INSERT INTO helpdesk.outcomes"
            " (request_id, route, category, sensitive, agreed, router, reply_visibility, reply_text,"
            " approval_id, result, latency_ms, model_ms)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (request_id) DO UPDATE SET route = EXCLUDED.route, category = EXCLUDED.category,"
            " sensitive = EXCLUDED.sensitive, agreed = EXCLUDED.agreed, router = EXCLUDED.router,"
            " reply_visibility = EXCLUDED.reply_visibility, reply_text = EXCLUDED.reply_text,"
            " approval_id = EXCLUDED.approval_id, result = EXCLUDED.result,"
            " latency_ms = EXCLUDED.latency_ms, model_ms = EXCLUDED.model_ms, created_at = now()",
            (
                o.request_id,
                o.route,
                o.category,
                bool(o.sensitive),
                bool(o.agreed),
                _jsonb(o.detail),
                o.reply.visibility if o.reply else None,
                o.reply.text if o.reply else None,
                o.approval_id,
                o.result,
                o.latency_ms,
                o.model_ms,
            ),
        )

    def log_tool_call(
        self,
        *,
        request_id,
        approval_id,
        acting_user,
        tool,
        args,
        mode,
        status,
        log_id=None,
        error=None,
        composio_user=None,
    ) -> None:
        self._run(
            "INSERT INTO audit.tool_calls (request_id, approval_id, acting_user, composio_user, tool, args,"
            " mode, status, log_id, error) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                request_id,
                approval_id,
                acting_user,
                composio_user or acting_user,
                tool,
                _audit_jsonb(args),
                mode,
                status,
                log_id,
                _mask(redact(error)),
            ),
        )

    # ---- approvals -------------------------------------------------------
    def create_approval(
        self, *, request_id, kind, approver_id, requested_by, subject_id, summary, payload
    ) -> str:
        aid = "apr_" + uuid.uuid4().hex[:10]
        # The payload holds the exact calls an approval will run, so it is stored as it is.
        self._run(
            "INSERT INTO helpdesk.approvals (id, request_id, kind, approver_id, requested_by, subject_id,"
            " summary, payload) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (aid, request_id, kind, approver_id, requested_by, subject_id, summary, Jsonb(payload)),
        )
        return aid

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        return self._one("SELECT * FROM helpdesk.approvals WHERE id = %s", (approval_id,))

    def decide_approval(
        self, approval_id: str, *, status: str, actor: str, reason: str, payload: dict | None = None
    ) -> bool:
        """Move a pending approval to "approved" or "rejected" and record who did it, in one
        transaction. False if someone else decided first: of two clicks at the same moment,
        only one gets to run the calls."""
        with self.pool.connection() as c:
            row = c.execute(
                "UPDATE helpdesk.approvals SET status = %s, decided_by = %s, decided_at = now(), reason = %s,"
                " payload = COALESCE(%s, payload) WHERE id = %s AND status = 'pending' RETURNING request_id",
                (status, actor, reason, Jsonb(payload) if payload is not None else None, approval_id),
            ).fetchone()
            if not row:
                return False
            detail = {"reason": reason} if status == "rejected" else {}
            c.execute(self._EVENT, (row["request_id"], approval_id, actor, f"approval_{status}", _audit_jsonb(detail)))
        return True

    def finish_approval(self, approval_id: str, *, status: str, result: str) -> None:
        self._run(
            "UPDATE helpdesk.approvals SET status = %s, result = %s WHERE id = %s AND status = 'approved'",
            (status, redact(result), approval_id),
        )

    def list_approvals(self, status: str | None = "pending", request_id: str | None = None) -> list[dict[str, Any]]:
        return self._run(
            "SELECT * FROM helpdesk.approvals WHERE (%s::text IS NULL OR status = %s)"
            " AND (%s::text IS NULL OR request_id = %s) ORDER BY created_at, id",
            (status, status, request_id, request_id),
        )

    # ---- paused agent loops ----------------------------------------------
    def save_run(
        self,
        approval_id: str,
        request_id: str,
        *,
        messages: list,
        facts: dict,
        screen: dict,
        pending_tool: bool,
    ) -> None:
        self._run(
            "INSERT INTO helpdesk.agent_runs"
            " (approval_id, request_id, messages, facts, screen, pending_tool, status)"
            " VALUES (%s, %s, %s, %s, %s, %s, 'paused')"
            " ON CONFLICT (approval_id) DO UPDATE SET request_id = EXCLUDED.request_id,"
            " messages = EXCLUDED.messages, facts = EXCLUDED.facts, screen = EXCLUDED.screen,"
            " pending_tool = EXCLUDED.pending_tool, status = 'paused', created_at = now()",
            (approval_id, request_id, _verbatim(messages), Jsonb(facts), Jsonb(screen), bool(pending_tool)),
        )

    def get_run(self, approval_id: str) -> dict[str, Any] | None:
        return self._one(
            "SELECT request_id, messages, facts, screen, pending_tool, status"
            " FROM helpdesk.agent_runs WHERE approval_id = %s",
            (approval_id,),
        )

    def update_run(self, approval_id: str, *, status: str) -> None:
        self._run("UPDATE helpdesk.agent_runs SET status = %s WHERE approval_id = %s", (status, approval_id))

    def get_request(self, request_id: str):
        from .envelope import Envelope

        r = self._one("SELECT * FROM helpdesk.requests WHERE id = %s", (request_id,))
        if not r:
            return None
        return Envelope(
            r["id"],
            r["source"],
            r["channel"],
            r["employee_id"],
            r["slack_handle"],
            r["received_at"],
            r["text"],
            r["label"],
        )

    def open_conversation(self, thread: str, employee_id: str | None) -> tuple[str, str] | None:
        """What this employee has said in a thread they started, and the helpdesk's last reply.

        None unless that reply was an answer or a question. Once a ticket is open or a person
        has the request, a reply must not start the agent again: it could act twice."""
        r = self._one(
            "SELECT r.text, o.reply_text, o.route, o.result"
            " FROM helpdesk.requests r JOIN helpdesk.outcomes o ON o.request_id = r.id"
            " WHERE r.employee_id = %s AND (r.id = %s OR o.router->>'thread' = %s)"
            " ORDER BY r.created_at DESC LIMIT 1",
            (employee_id, thread, thread),
        )
        if not r or not (r["route"] == "clarify" or (r["route"] == "agent" and r["result"].startswith("answered"))):
            return None
        return r["text"], r["reply_text"] or ""

    # ---- deliveries --------------------------------------------------------
    def claim_delivery(self, key: str) -> str | None:
        """Claim a delivery before acting on it. Returns None if it is new, otherwise
        the status an earlier attempt left: "started", "done" or "failed"."""
        if self._one(
            "INSERT INTO helpdesk.deliveries (key, status) VALUES (%s, 'started')"
            " ON CONFLICT (key) DO NOTHING RETURNING key",
            (key,),
        ):
            return None
        return self._one("SELECT status FROM helpdesk.deliveries WHERE key = %s", (key,))["status"]

    def finish_delivery(self, key: str, status: str) -> None:
        self._run("UPDATE helpdesk.deliveries SET status = %s WHERE key = %s", (status, key))

    # ---- llm cache -------------------------------------------------------
    def cache_get(self, key: str) -> tuple[dict, int] | None:
        r = self._one("SELECT response, model_ms FROM cache.llm_responses WHERE key = %s", (key,))
        return (r["response"], r["model_ms"]) if r else None

    def cache_put(self, key: str, response: dict, model_ms: int) -> None:
        self._run(
            "INSERT INTO cache.llm_responses (key, response, model_ms) VALUES (%s, %s, %s)"
            " ON CONFLICT (key) DO UPDATE SET response = EXCLUDED.response,"
            " model_ms = EXCLUDED.model_ms, created_at = now()",
            (key, _verbatim(response), model_ms),
        )

    # ---- reads for reports ----------------------------------------------
    def latest_request_id(self) -> str | None:
        r = self._one("SELECT id FROM helpdesk.requests ORDER BY created_at DESC, id DESC LIMIT 1")
        return r["id"] if r else None

    def calls_by_account(self) -> dict[str, int]:
        rows = self._run(
            "SELECT composio_user, count(*) AS n FROM audit.tool_calls GROUP BY composio_user ORDER BY n DESC, 1"
        )
        return {str(r["composio_user"]): r["n"] for r in rows}

    def trail(self, request_id: str) -> dict[str, list[dict]]:
        def q(sql: str) -> list[dict]:
            return self._run(sql, (request_id,))

        return {
            "request": q("SELECT * FROM helpdesk.requests WHERE id = %s"),
            "outcome": q("SELECT * FROM helpdesk.outcomes WHERE request_id = %s"),
            "tool_calls": q("SELECT * FROM audit.tool_calls WHERE request_id = %s ORDER BY id"),
            "approvals": q("SELECT * FROM helpdesk.approvals WHERE request_id = %s ORDER BY created_at"),
            "agent_runs": q(
                "SELECT approval_id, status, created_at FROM helpdesk.agent_runs WHERE request_id = %s"
            ),
            "events": q("SELECT * FROM audit.events WHERE request_id = %s ORDER BY id"),
        }
