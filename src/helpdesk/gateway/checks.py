"""Checks on what the model returns, before anything leaves the gateway.

The model's final result is JSON (status, reply). `verify_result` compares it with
what actually happened in the session, recorded by code in RunFacts. A result that
fails any check is never sent.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .redact import personal_details

STATUSES = ["answered", "ticket_opened", "handed_off", "declined"]
MAX_REPLY_CHARS = 600

RESULT_FORMAT = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": STATUSES},
        "reply": {"type": "string"},
    },
    "required": ["status", "reply"],
}


@dataclass
class RunFacts:
    """What actually happened during a session, recorded by code, not by the model."""

    tickets_ok: int = 0
    handoffs: int = 0
    own_record_read: bool = False
    refused: list[str] = field(default_factory=list)
    tool_outputs: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    attempts: dict[str, int] = field(default_factory=dict)


_NUM_RX = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?"  # money
    r"|\b\d[\d,]*(?:\.\d+)?\s?%"  # percentages
    r"|\b\d[\d,]*(?:\.\d+)?\s*(?:business\s+)?(?:days?|weeks?|months?|years?|hours?)\b"
    r"|\b\d{2,}[\d,]*\b"
)  # any number of 10 or more
_URL_RX = re.compile(r"\S+://\S+")
TOOL_NAME_RX = re.compile(r"\b(?:open_it_ticket|hand_off_to_people_team|get_record|get_pto_balance)\b(?:\(\))?")


def _digits(s: str) -> str:
    return re.sub(r"[^\d.]", "", s).strip(".")


def unsupported_numbers(reply: str, sources: str) -> list[str]:
    """Numbers in the reply that appear in none of the sources (policies, the
    employee's message, tool results)."""
    corpus = sources.replace(",", "")
    out = []
    for m in _NUM_RX.finditer(_URL_RX.sub("", reply)):
        d = _digits(m.group(0))
        if d and not re.search(r"(?<![\d.])" + re.escape(d) + r"(?![\d])", corpus):
            out.append(m.group(0).strip())
    return out


def verify_result(raw: str, facts: RunFacts, sources: str, policies: str = "") -> tuple[dict | None, list[str]]:
    """Check the model's structured result against the facts, and for personal details that
    aren't in the policies. Returns the result (or None) and why it was rejected."""
    try:
        res = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None, ["result is not valid JSON"]
    if not isinstance(res, dict):
        return None, ["result is not a JSON object"]
    problems = []
    status, reply = res.get("status"), res.get("reply")
    if status not in STATUSES:
        problems.append(f"unknown status {status!r}")
    if not isinstance(reply, str) or not reply.strip():
        problems.append("empty reply")
        reply = ""
    if len(reply) > MAX_REPLY_CHARS:
        problems.append("reply too long")
    if status == "ticket_opened" and facts.tickets_ok == 0:
        problems.append("claims a ticket was opened, but no ticket call succeeded")
    if status == "handed_off" and facts.handoffs == 0:
        problems.append("claims a hand-off, but none was made")
    if TOOL_NAME_RX.search(reply):
        problems.append("reply names an internal tool")
    leaks = personal_details(reply, policies)
    if leaks:
        problems.append(f"reply contains personal details: {', '.join(leaks)}")
    nums = unsupported_numbers(reply, sources)
    if nums:
        problems.append(f"numbers not found in policies or tool results: {nums}")
    return (res if not problems else None), problems
