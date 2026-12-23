"""SQLite store: requests, outcomes, tool calls, approvals and an audit trail.

Policy 17: record every request with who asked, how it was screened, which tools ran,
who approved or rejected it, and the result.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
  id TEXT PRIMARY KEY, source TEXT, channel TEXT, employee_id TEXT, slack_handle TEXT,
  received_at TEXT, text TEXT, label_json TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS outcomes (
  request_id TEXT PRIMARY KEY, route TEXT, category TEXT, sensitive INTEGER, agreed INTEGER,
  router_json TEXT, reply_visibility TEXT, reply_text TEXT, approval_id TEXT, result TEXT,
  latency_ms INTEGER, model_ms INTEGER, created_at TEXT
);
CREATE TABLE IF NOT EXISTS tool_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, approval_id TEXT, acting_user TEXT,
  tool TEXT, args_json TEXT, mode TEXT, status TEXT, log_id TEXT, error TEXT, created_at TEXT,
  composio_user TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, request_id TEXT, kind TEXT, approver_id TEXT, requested_by TEXT,
  subject_id TEXT, summary TEXT, payload_json TEXT, status TEXT, decided_by TEXT,
  decided_at TEXT, reason TEXT, result TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, request_id TEXT, approval_id TEXT, actor TEXT,
  event TEXT, detail_json TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_runs (
  approval_id TEXT PRIMARY KEY, request_id TEXT, messages_json TEXT, facts_json TEXT,
  screen_json TEXT, pending_tool INTEGER, status TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS deliveries (
  key TEXT PRIMARY KEY, status TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS llm_cache (
  key TEXT PRIMARY KEY, response_json TEXT, model_ms INTEGER, created_at TEXT
);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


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


class Store:
    def __init__(self, path: Path | str, check_same_thread: bool = True):
        path = Path(path)
        if str(path) != ":memory:":
            # The store holds personal data: keep it readable by its owner only.
            path.parent.mkdir(parents=True, exist_ok=True)
            os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
            os.chmod(path, 0o600)
        self.db = sqlite3.connect(str(path), check_same_thread=check_same_thread)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(tool_calls)")}
        if "composio_user" not in cols:  # databases created before the column existed
            self.db.execute("ALTER TABLE tool_calls ADD COLUMN composio_user TEXT")

    # ---- lifecycle -------------------------------------------------------
    def reset(self, keep_llm_cache: bool = True) -> None:
        for t in ("requests", "outcomes", "tool_calls", "approvals", "events", "agent_runs"):
            self.db.execute(f"DELETE FROM {t}")
        if not keep_llm_cache:
            self.db.execute("DELETE FROM llm_cache")
        self.db.commit()

    # ---- audit -----------------------------------------------------------
    def event(
        self,
        event: str,
        *,
        actor: str,
        request_id: str | None = None,
        approval_id: str | None = None,
        **detail: Any,
    ) -> None:
        self.db.execute(
            "INSERT INTO events (request_id, approval_id, actor, event, detail_json, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (request_id, approval_id, actor, event, redact(json.dumps(detail, default=str)), now()),
        )
        self.db.commit()

    def save_request(self, env) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO requests VALUES (?,?,?,?,?,?,?,?,?)",
            (
                env.request_id,
                env.source,
                env.channel,
                env.employee_id,
                env.slack_handle,
                env.received_at,
                env.text,
                json.dumps(env.label) if env.label else None,
                now(),
            ),
        )
        self.db.commit()

    def save_outcome(self, o) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                o.request_id,
                o.route,
                o.category,
                int(o.sensitive),
                int(o.agreed),
                json.dumps(o.detail, default=str),
                o.reply.visibility if o.reply else None,
                o.reply.text if o.reply else None,
                o.approval_id,
                o.result,
                o.latency_ms,
                o.model_ms,
                now(),
            ),
        )
        self.db.commit()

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
        self.db.execute(
            "INSERT INTO tool_calls (request_id, approval_id, acting_user, tool, args_json, mode,"
            " status, log_id, error, created_at, composio_user) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                request_id,
                approval_id,
                acting_user,
                tool,
                json.dumps(args, default=str),
                mode,
                status,
                log_id,
                redact(error),
                now(),
                composio_user or acting_user,
            ),
        )
        self.db.commit()

    # ---- approvals -------------------------------------------------------
    def create_approval(
        self, *, request_id, kind, approver_id, requested_by, subject_id, summary, payload
    ) -> str:
        aid = "apr_" + uuid.uuid4().hex[:10]
        self.db.execute(
            "INSERT INTO approvals (id, request_id, kind, approver_id, requested_by, subject_id,"
            " summary, payload_json, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                aid,
                request_id,
                kind,
                approver_id,
                requested_by,
                subject_id,
                summary,
                json.dumps(payload),
                "pending",
                now(),
            ),
        )
        self.db.commit()
        return aid

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        return d

    def update_approval(self, approval_id: str, **fields: Any) -> None:
        cols = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE approvals SET {cols} WHERE id=?", (*fields.values(), approval_id))
        self.db.commit()

    def list_approvals(self, status: str | None = "pending") -> list[dict[str, Any]]:
        q = "SELECT * FROM approvals" + (" WHERE status=?" if status else "") + " ORDER BY created_at, id"
        rows = self.db.execute(q, (status,) if status else ()).fetchall()
        return [dict(r) for r in rows]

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
        self.db.execute(
            "INSERT OR REPLACE INTO agent_runs VALUES (?,?,?,?,?,?,?,?)",
            (
                approval_id,
                request_id,
                json.dumps(messages, default=str),
                json.dumps(facts),
                json.dumps(screen),
                int(pending_tool),
                "paused",
                now(),
            ),
        )
        self.db.commit()

    def get_run(self, approval_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM agent_runs WHERE approval_id=?", (approval_id,)).fetchone()
        if not row:
            return None
        return {
            "request_id": row["request_id"],
            "messages": json.loads(row["messages_json"]),
            "facts": json.loads(row["facts_json"]),
            "screen": json.loads(row["screen_json"]),
            "pending_tool": bool(row["pending_tool"]),
            "status": row["status"],
        }

    def update_run(self, approval_id: str, *, status: str) -> None:
        self.db.execute("UPDATE agent_runs SET status=? WHERE approval_id=?", (status, approval_id))
        self.db.commit()

    def get_request(self, request_id: str):
        from .envelope import Envelope

        r = self.db.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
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
            json.loads(r["label_json"]) if r["label_json"] else None,
        )

    # ---- queued deliveries (AgentCore) -------------------------------------
    def claim_delivery(self, key: str) -> str | None:
        """Claim a delivery before acting on it. Returns None if it is new, otherwise
        the status an earlier attempt left: "started", "done" or "failed"."""
        cur = self.db.execute("INSERT OR IGNORE INTO deliveries VALUES (?,?,?)", (key, "started", now()))
        self.db.commit()
        if cur.rowcount:
            return None
        return self.db.execute("SELECT status FROM deliveries WHERE key=?", (key,)).fetchone()[0]

    def finish_delivery(self, key: str, status: str) -> None:
        self.db.execute("UPDATE deliveries SET status=? WHERE key=?", (status, key))
        self.db.commit()

    # ---- llm cache -------------------------------------------------------
    def cache_get(self, key: str) -> tuple[dict, int] | None:
        row = self.db.execute("SELECT response_json, model_ms FROM llm_cache WHERE key=?", (key,)).fetchone()
        return (json.loads(row[0]), row[1]) if row else None

    def cache_put(self, key: str, response: dict, model_ms: int) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO llm_cache VALUES (?,?,?,?)", (key, json.dumps(response), model_ms, now())
        )
        self.db.commit()

    # ---- reads for reports ----------------------------------------------
    def trail(self, request_id: str) -> dict[str, list[dict]]:
        q = lambda sql: [dict(r) for r in self.db.execute(sql, (request_id,)).fetchall()]
        return {
            "request": q("SELECT * FROM requests WHERE id=?"),
            "outcome": q("SELECT * FROM outcomes WHERE request_id=?"),
            "tool_calls": q("SELECT * FROM tool_calls WHERE request_id=? ORDER BY id"),
            "approvals": q("SELECT * FROM approvals WHERE request_id=?"),
            "agent_runs": q("SELECT approval_id, status, created_at FROM agent_runs WHERE request_id=?"),
            "events": q("SELECT * FROM events WHERE request_id=? ORDER BY id"),
        }
