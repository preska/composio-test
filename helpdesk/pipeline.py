"""One request, end to end: record -> enrich -> route -> handle -> record."""

from __future__ import annotations

import time

from . import approvals
from .agent import Agent
from .config import Settings
from .envelope import Envelope, Outcome
from .gateway import ComposioExecutor, Gateway, GatewayDenied
from .llm import Ollama
from .roster import Roster
from .router import route
from .store import Store
from .workflows import address


class Helpdesk:
    def __init__(self, settings: Settings, store: Store, *, use_model: bool = True,
                 use_agent: bool = True, use_cache: bool = True):
        self.s = settings
        self.store = store
        self.roster = Roster()
        executor = None
        if not settings.dry_run and settings.live_users:
            executor = ComposioExecutor(settings)
        self.gw = Gateway(settings, store, self.roster, executor)
        self.llm = Ollama(settings.ollama_host, settings.ollama_model, store, use_cache) if use_model else None
        self.agent = Agent(self.llm, self.gw, store) if (use_agent and self.llm) else None

    def handle(self, env: Envelope) -> Outcome:
        t0 = time.monotonic()
        wait0 = self.llm.wait_ms if self.llm else 0
        self.store.save_request(env)
        self.roster.enrich(env)
        self.store.event("received", actor=env.employee_id, request_id=env.request_id,
                         source=env.source, verified=env.employee is not None)

        u0 = dict(self.llm.usage) if self.llm else None
        d = route(env, self.roster, self.llm)
        u1 = dict(self.llm.usage) if self.llm else None
        self.store.event("routed", actor="router", request_id=env.request_id, route=d.route,
                         category=d.category, sensitive=d.sensitive, agreed=d.agreed)
        model_ms = d.model_ms
        approval_id = None
        detail = d.detail()

        try:
            if d.route == "human_review":
                approval_id, reply, prop = approvals.intake(env, d, self.gw, self.store)
                result = f"sent for review ({prop.kind})"
                detail["proposal"] = {"kind": prop.kind, "summary": prop.summary, "notes": prop.notes,
                                      "calls": len(prop.calls)}
            elif d.route == "workflow:address_change":
                reply, result, extra = address.run(env, self.gw)
                detail.update(extra)
            elif self.agent:
                reply, result, extra, ms = self.agent.run(env)
                model_ms += ms
                detail.update(extra)
            else:
                reply, result = None, "agent disabled"
        except (address.AddressChangeFailed, GatewayDenied) as e:
            # A workflow that can't finish safely falls back to a person.
            self.store.event("workflow_failed", actor="helpdesk", request_id=env.request_id, error=str(e))
            approval_id, reply, _ = approvals.intake(env, d, self.gw, self.store)
            result = f"workflow failed, sent for review: {e}"

        detail["router_model_ms"] = d.model_ms
        if self.llm:
            u2 = self.llm.usage
            detail["usage"] = {
                "router": {k: u1[k] - u0[k] for k in u0},
                "handler": {k: u2[k] - u1[k] for k in u0},
            }
        # latency_ms excludes time spent waiting on the model; the report adds model_ms
        # (Ollama's recorded duration), so cached and uncached runs measure the same thing.
        waited = (self.llm.wait_ms - wait0) if self.llm else 0
        processing_ms = max(0, int((time.monotonic() - t0) * 1000) - waited)
        o = Outcome(env.request_id, d.route, d.category, d.sensitive, d.agreed, reply,
                    approval_id, result, detail, processing_ms, model_ms)
        self.store.save_outcome(o)
        self.store.event("replied", actor="helpdesk", request_id=env.request_id,
                         visibility=reply.visibility if reply else None, result=result)
        return o
