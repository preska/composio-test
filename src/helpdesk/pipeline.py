"""Connects a transport (Slack, the CLI, a replay) to the agent and the gateway.

  handle(envelope): the gateway opens a session for the caller, the agent runs its
                    loop in it, and the outcome is recorded
  resume(approval): after an approver decides, the paused loop continues and the
                    reply for the requester comes back

This module makes no decisions. Identity, policy and every call to the model or a
tool belong to the gateway; the goal and the loop belong to the agent.
"""

from __future__ import annotations

import time

from .agent import Agent
from .config import Settings
from .envelope import Envelope, Outcome, Reply
from .gateway import ComposioExecutor, Gateway, Result
from .llm import Claude, ModelUnavailable
from .roster import Roster
from .store import Store


class Helpdesk:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        *,
        use_model: bool = True,
        use_agent: bool = True,
        use_cache: bool = True,
    ):
        self.s = settings
        self.store = store
        self.roster = Roster()
        executor = None
        if not settings.dry_run and settings.live_users:
            settings.require_live()
            executor = ComposioExecutor(settings)
        llm = Claude(store=store, use_cache=use_cache, providers=settings.providers()) if use_model else None
        self.llm = llm
        self.gw = Gateway(settings, store, self.roster, executor, llm)
        self.agent = Agent() if (use_agent and llm) else None

    def handle(self, env: Envelope) -> Outcome:
        t0 = time.monotonic()
        wait0 = self.llm.wait_ms if self.llm else 0
        self.store.save_request(env)

        u0 = dict(self.llm.usage) if self.llm else None
        opened = self.gw.open(env)
        u1 = dict(self.llm.usage) if self.llm else None
        if isinstance(opened, Result):
            r = opened
        elif self.agent is None:
            r = opened.fail("agent disabled")
        else:
            try:
                r = self.agent.run(opened)
            except ModelUnavailable:
                r = opened.fail("model unavailable")

        sc = r.screen
        detail = {**sc.detail(), **r.detail, "screen_model_ms": sc.model_ms}
        if self.llm and u0 is not None and u1 is not None:
            u2 = self.llm.usage
            detail["usage"] = {
                "screen": {k: u1[k] - u0[k] for k in u0},
                "agent": {k: u2[k] - u1[k] for k in u0},
            }
        # latency_ms excludes time spent waiting on the model; the report adds model_ms
        # (the recorded API call time), so cached and uncached runs measure the same thing.
        waited = (self.llm.wait_ms - wait0) if self.llm else 0
        processing_ms = max(0, int((time.monotonic() - t0) * 1000) - waited)
        o = Outcome(
            env.request_id,
            r.route,
            sc.category,
            sc.sensitive,
            sc.agreed,
            r.reply,
            r.approval_id,
            r.result,
            detail,
            processing_ms,
            sc.model_ms + r.model_ms,
        )
        self.store.save_outcome(o)
        self.store.event(
            "replied",
            actor="helpdesk",
            request_id=env.request_id,
            visibility=r.reply.visibility if r.reply else None,
            result=r.result,
        )
        return o

    def resume(self, approval_id: str) -> Reply | None:
        """Continue the loop that paused on this approval. Returns the reply for the
        requester, or None if no loop was paused on it."""
        found = self.gw.resume(approval_id)
        if not found:
            return None
        session, msgs, decision = found
        if self.agent is None:
            r = session.fail("agent disabled")
        else:
            try:
                r = self.agent.resume(session, msgs, decision)
            except ModelUnavailable:
                r = session.fail("model unavailable")
        self.store.event(
            "replied",
            actor="helpdesk",
            request_id=session.env.request_id,
            approval_id=approval_id,
            visibility=r.reply.visibility if r.reply else None,
            result=r.result,
        )
        return r.reply
