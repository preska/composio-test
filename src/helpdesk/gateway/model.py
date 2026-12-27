"""The gateway's path to the model: every call made for a request leaves an audit event.

The event says what the call was for, which model answered, its size and the tools it
asked for. The messages themselves are not copied into the audit log.
"""

from __future__ import annotations

from typing import Any

from ..llm import ChatResult, Claude
from ..store import Store


class AuditedModel:
    def __init__(self, llm: Claude, store: Store, request_id: str, purpose: str):
        self.llm = llm
        self.store = store
        self.request_id = request_id
        self.purpose = purpose  # "classify" | "agent" | "report"

    def chat(self, messages: list[dict], **kw: Any) -> ChatResult:
        try:
            r = self.llm.chat(messages, **kw)
        except Exception as e:
            self._record(status="failed", error=f"{type(e).__name__}: {e}"[:500])
            raise
        self._record(
            status="ok",
            model=r.model or None,  # unknown for responses cached before it was stored
            prompt_tokens=r.prompt_tokens,
            output_tokens=r.output_tokens,
            model_ms=r.model_ms,
            cached=r.cached,
            tools_requested=[c["function"]["name"] for c in r.message.get("tool_calls") or []],
        )
        return r

    def _record(self, **detail: Any) -> None:
        self.store.event("model_call", actor="gateway", request_id=self.request_id, purpose=self.purpose, **detail)
