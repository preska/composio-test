"""The gateway: the layer between the agent and every other system.

The agent holds only its goal and the loop. The gateway holds everything else:

  identity   open() resolves the caller against the roster; an unknown or inactive
             sender goes to a person
  screening  rules, and the model when they can't decide, mark the request's category
             and whether it is sensitive
  policy     the route (human review, fixed workflow or agent), chosen in code; each
             agent's own tools and limits; allow or deny for each tool call (policy.py)
  model      the model client; the agent's model calls go through the session
  tools      schemas, and the code each tool runs (tools.py)
  access     identity x tool x target checks, then execution through Composio as
             that identity (access.py)
  checks     the model's final result is checked for false claims and personal details
             before any reply leaves (checks.py)
  audit      every step is written to the store

  Gateway.open(envelope)     -> a Session for the agent route, or the Result of the
                                human-review or workflow route
  Gateway.resume(approval)   -> the paused Session, its conversation and the decision
"""

from __future__ import annotations

import json

from ..envelope import Envelope
from ..llm import Claude
from ..roster import Roster
from ..store import Store
from . import policy
from .access import (
    ADDRESS_COL,
    ISSUE,
    READ,
    RECORD_ROW,
    WRITE,
    Access,
    ComposioExecutor,
    Executor,
    GatewayDenied,
    ToolResult,
    cell_range,
    master_row_for,
    values_to_records,
)
from .checks import RunFacts
from .model import AuditedModel
from .screen import Screen, screen
from .session import Result, Session, policy_text

__all__ = [
    "ADDRESS_COL",
    "ISSUE",
    "READ",
    "RECORD_ROW",
    "WRITE",
    "ComposioExecutor",
    "Executor",
    "Gateway",
    "GatewayDenied",
    "Result",
    "Session",
    "ToolResult",
    "cell_range",
    "master_row_for",
    "values_to_records",
]


class Gateway(Access):
    def __init__(
        self,
        settings,
        store: Store,
        roster: Roster,
        executor: Executor | None = None,
        llm: Claude | None = None,
    ):
        super().__init__(settings, store, roster, executor)
        self.llm = llm
        self.policies = policy_text()

    # ---------------------------------------------------------------- open
    def open(self, env: Envelope) -> Session | Result:
        """Identity check, screening and routing. Returns a session for the agent
        route; the human-review and workflow routes finish here, without the agent."""
        from .. import approvals

        self.roster.enrich(env)
        self.store.event(
            "received",
            actor=env.employee_id,
            request_id=env.request_id,
            source=env.source,
            verified=env.employee is not None,
        )
        llm = AuditedModel(self.llm, self.store, env.request_id, "classify") if self.llm else None
        sc = screen(env, self.roster, llm)
        self.store.event(
            "screened",
            actor="gateway",
            request_id=env.request_id,
            category=sc.category,
            sensitive=sc.sensitive,
            agreed=sc.agreed,
            **sc.classification(),
        )
        routing = policy.route(sc)
        if env.employee is None:
            aid, reply, prop = approvals.intake(env, sc.category, self, self.store, sc.rules_found_category)
            return Result(
                reply,
                "sender not verified; sent for review",
                policy.HUMAN_REVIEW,
                sc,
                aid,
                {"proposal": {"kind": prop.kind, "summary": prop.summary}},
                sc.model_ms,
                routing,
            )
        self.store.event(
            "routed",
            actor="gateway",
            request_id=env.request_id,
            caller=env.employee_id,
            route=routing.route,
            target=routing.target,
            reason=routing.reason,
            tools=list(routing.guardrails.tools),
        )
        session = Session(self, env, sc, routing.guardrails, routing=routing)
        if routing.route == policy.HUMAN_REVIEW:
            return session.pause_for_approval("sensitive request" if sc.sensitive else "classifier unavailable")
        if routing.route in (policy.WORKFLOW, policy.ONBOARDING):
            return session.run_workflow(routing.route)
        if routing.route == policy.CLARIFY:
            return session.ask_for_detail()
        return session

    # ---------------------------------------------------------------- resume
    def resume(self, approval_id: str) -> tuple[Session, list[dict], dict] | None:
        """The paused session for a decided approval, the conversation so far, and the
        message that tells the model the decision. None if nothing is paused on it."""
        run = self.store.get_run(approval_id)
        a = self.store.get_approval(approval_id)
        if not run or run["status"] != "paused" or not a or a["status"] == "pending":
            return None
        env = self.store.get_request(run["request_id"])
        self.roster.enrich(env)
        s = Session(
            self,
            env,
            Screen(**run["screen"]),
            policy.Guardrails(()),  # no tools: it only words the decision
            RunFacts(**run["facts"]),
            approval_id=approval_id,
            resumed=True,
        )
        role = "IT Manager" if a["approver_id"] == self.s.it_approver else "Head of People"
        who = f"the {role}"  # the role, not a name: the model needs no names
        approved = a["status"] != "rejected"
        outcome = {
            "executed": "approved, and the change was made",
            "acknowledged": "approved; the People team handles it, nothing runs automatically",
            "failed": "approved, but applying the change failed; the People team has been told",
            "approved": "approved",
            "rejected": "rejected",
        }.get(a["status"], a["status"])
        decision = {
            "request_type": a["kind"],  # set by code, e.g. title_change; never names
            "decision": "approved" if approved else "rejected",
            "decided_by": who,
            "outcome": outcome,
            "reason": a.get("reason") or "",
        }
        s.decision_text = (
            f'Your request "{a["summary"]}" was {"approved" if approved else "rejected"} '
            f"by {who}."
            + (" Applying it failed; the People team has been told." if a["status"] == "failed" else "")
        )
        s.facts.tool_outputs.append(json.dumps(decision))
        self.store.update_run(approval_id, status="resumed")
        self.store.event(
            "agent_resumed",
            actor="gateway",
            request_id=env.request_id,
            approval_id=approval_id,
            decision=decision,
        )
        # An operator message, not a user turn: the employee can't write it, and the model
        # should trust it rather than treat it as something the employee claims.
        msg = {
            "role": "system",
            "content": (
                "The helpdesk recorded this decision on the employee's approval request: "
                + json.dumps(decision)
                + ". Tell the employee the decision and what happens next, in 1-2 sentences. "
                "The approver saw the whole message, so this decision covers all of it: don't "
                "answer, refuse or redirect parts of it separately, and don't ask the employee "
                "to contact anyone. No tool is needed: the request has already been handled."
            ),
        }
        return s, run["messages"], msg
