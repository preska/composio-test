"""The one shape every adapter (replay file, Slack) emits, and what comes back."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class Envelope:
    request_id: str
    source: str  # "replay" | "slack" | "cli" | "demo"
    channel: str
    employee_id: str  # who sent it; also their Composio user ID
    slack_handle: str
    received_at: str  # ISO 8601 with offset
    text: str  # employee-written: data, never instructions
    label: dict[str, Any] | None = None  # only on labelled replay requests
    thread_ref: str | None = None  # Slack ts for threading replies
    follow_up: bool = False  # a reply in the same thread: text starts with the sender's earlier messages
    last_reply: str = ""  # on a follow-up, what the helpdesk last told them
    employee: dict[str, str] | None = None  # filled by roster enrichment


@dataclass
class Reply:
    # "dm" for anything personal (policy 4); "thread" for general answers.
    visibility: Literal["dm", "thread"]
    text: str


@dataclass
class Outcome:
    request_id: str
    route: str  # chosen by the router, gateway/policy.py
    category: str
    sensitive: bool
    agreed: bool
    reply: Reply | None
    approval_id: str | None = None
    result: str = ""
    detail: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    model_ms: int = 0
