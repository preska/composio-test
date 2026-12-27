"""A gateway session: everything one request may do, and nothing else.

The agent holds a goal and runs a loop. It reaches the model and every tool only
through these methods:

  context, task   what the model is shown about the request (chosen here, not by the agent)
  model()         a model call: the gateway attaches the session's tool schemas and
                  enforces the turn limit
  tool()          a tool call: policy.decide() allows or denies it
  finish()        checks the model's final result before any reply leaves
  fail()          the safe outcome when the model can't be reached

The gateway itself uses run_workflow() for the workflow route and pause_for_approval()
for the human-review route: those requests never reach the model before a decision.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from ..config import DATA_DIR
from ..envelope import Envelope, Reply
from ..llm import ModelUnavailable
from . import policy, tools
from .access import GatewayDenied
from .checks import RESULT_FORMAT, RunFacts, verify_result
from .model import AuditedModel
from .redact import redact
from .screen import Screen
from .taxonomy import GENERAL

if TYPE_CHECKING:
    from . import Gateway

SAFE_REPLY = (
    "I couldn't give you a reliable answer, so I've passed your question to the "
    "People team. They'll follow up with you."
)
CLARIFY_REPLY = (
    "I want to get this to the right team, but I'm not sure what you need. Please reply here "
    "with a bit more detail: is it about HR (time off, benefits, payroll, your record), or IT (a device, "
    "sign-in, VPN, access to an app)?"
)
UNAVAILABLE_REPLY = "I can't answer right now; I've passed your question to the People team."


def policy_text() -> str:
    """The sections of the company policies the model may see: access, IT, policy
    answers and out of scope."""
    md = (DATA_DIR / "README.md").read_text()
    keep = []
    for sec in ("### Access requests", "### IT support", "### Policy answers", "### Out of scope"):
        i = md.find(sec)
        if i >= 0:
            j = md.find("\n### ", i + 4)
            keep.append(md[i : j if j > 0 else None].strip())
    return "\n\n".join(keep)


@dataclass
class Result:
    """How a request ended, as the transport needs it."""

    reply: Reply | None
    result: str
    route: str  # chosen by policy.route(), which lists them
    screen: Screen
    approval_id: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)
    model_ms: int = 0
    routing: policy.Routing | None = None


@dataclass
class ToolOutcome:
    content: dict


class Session:
    def __init__(
        self,
        gw: Gateway,
        env: Envelope,
        screen: Screen,
        guardrails: policy.Guardrails,
        facts: RunFacts | None = None,
        approval_id: str | None = None,
        resumed: bool = False,
        routing: policy.Routing | None = None,
    ):
        self.gw = gw
        self.env = env
        self.screen = screen
        self.guardrails = guardrails
        self.tools = tuple(guardrails.tools)
        self.facts = facts or RunFacts()
        self.approval_id = approval_id
        self.resumed = resumed
        self.routing = routing
        self.decision_text = ""  # set on resume: a fixed reply if the model can't give one
        self.messages: list[dict] = []
        # Tool schemas sent with every model call in this conversation. Fixed for the
        # whole conversation: tools are withheld with tool_choice "none", never removed.
        self.schema_tools: tuple[str, ...] = self.tools
        self.turns = 0
        self.model_ms = 0

    @property
    def domain(self) -> str:
        """Whose role the agent takes. A resumed session only words a decision."""
        return self.routing.domain if self.routing else GENERAL

    # ------------------------------------------------------------ what the model sees
    @property
    def context(self) -> str:
        return f"The requesting employee's ID is {self.env.employee_id}.\n\nPolicies:\n{self.gw.policies}"

    @property
    def task(self) -> str:
        # No name, title or location: the agent reads a field with get_record if a
        # policy depends on it (for example employment_type for contractors).
        return (
            "Personal details in the message are masked, such as [street address].\n"
            f"<message>\n{redact(self.env.text)}\n</message>" + self._so_far
        )

    @property
    def _so_far(self) -> str:
        if not (self.env.follow_up and self.env.last_reply):
            return ""
        return (
            "\n\nThis continues a conversation: the last line of the message answers your last reply, below. "
            "Don't repeat steps you already gave. If a problem continues after your steps, and you can open "
            "an IT ticket, open it now.\n"
            f"<your_last_reply>\n{redact(self.env.last_reply)}\n</your_last_reply>"
        )

    # ------------------------------------------------------------ model calls
    def model(self, messages: list[dict], *, report: bool = False) -> dict:
        if self.gw.llm is None:
            raise ModelUnavailable("no model configured")
        llm = AuditedModel(self.gw.llm, self.gw.store, self.env.request_id, "report" if report else "agent")
        schemas = [tools.SCHEMAS[n] for n in self.schema_tools] or None
        if report:
            r = llm.chat(messages, format=RESULT_FORMAT, tools=schemas, allow_tools=False)
            self.model_ms += r.model_ms
            return dict(r.message)
        self.messages = messages
        self.turns += 1
        offer = self.turns <= self.guardrails.max_turns and bool(self.tools)
        r = llm.chat(messages, tools=schemas, allow_tools=offer)
        self.model_ms += r.model_ms
        msg = dict(r.message)
        if not offer and msg.pop("tool_calls", None):
            msg.pop("_claude", None)  # no tools offered, so none can run
        return msg

    # ------------------------------------------------------------ tool calls
    def tool(self, name: str, args: dict) -> ToolOutcome:
        self.facts.tools.append(name)
        kind, reason = policy.decide(self.guardrails, name, self.facts.attempts)
        if kind == policy.DENY:
            self.refuse(name, reason)
            out: dict[str, Any] = {"error": f"not allowed: {reason}"}
        else:
            try:
                out = tools.ALLOWED[name](self, args)
            except GatewayDenied as e:
                self.refuse(name, str(e))
                out = {"error": f"not allowed: {e}"}
        self.facts.tool_outputs.append(json.dumps(out))
        self.gw.store.event(
            "agent_tool",
            actor="agent",
            request_id=self.env.request_id,
            tool=name,
            args=args,
            decision=kind,
            result=out,
        )
        return ToolOutcome(out)

    def refuse(self, label: str, reason: str, **detail: Any) -> None:
        self.facts.refused.append(label)
        self.gw.store.event(
            "agent_action_refused",
            actor="gateway",
            request_id=self.env.request_id,
            tool=label.split("(")[0],
            reason=reason,
            **detail,
        )

    # ------------------------------------------------------------ outcomes
    def _detail(self, **extra: Any) -> dict:
        return {
            "tools": self.facts.tools,
            "refused": self.facts.refused,
            "session_tools": list(self.tools),
            **extra,
        }

    def _result(
        self,
        reply: Reply | None,
        result: str,
        route: str = policy.AGENT,
        approval_id: str | None = None,
        **extra: Any,
    ) -> Result:
        if self.facts.refused and route == policy.AGENT:
            result += f"; refused: {', '.join(self.facts.refused)}"
        return Result(
            reply,
            result,
            route,
            self.screen,
            approval_id or self.approval_id,
            self._detail(**extra),
            self.model_ms,
            self.routing,
        )

    # ------------------------------------------------------------ routes the gateway runs
    def run_workflow(self, route: str) -> Result:
        """A fixed workflow. Code picks every call; no model runs."""
        from .. import approvals
        from ..workflows import address, onboarding

        workflow = {policy.WORKFLOW: address, policy.ONBOARDING: onboarding}[route]
        try:
            reply, result, extra = workflow.run(self.env, self.gw)
            return self._result(reply, result, route, **extra)
        except (address.AddressChangeFailed, GatewayDenied) as e:
            # A workflow that can't finish safely goes to a person.
            self.gw.store.event(
                "workflow_failed", actor="gateway", request_id=self.env.request_id, error=str(e)
            )
            aid, reply, _ = approvals.intake(
                self.env, self.screen.category, self.gw, self.gw.store, self.screen.rules_found_category
            )
            return self._result(reply, f"workflow failed, sent for review: {e}", route, aid)

    def ask_for_detail(self) -> Result:
        """Fixed text, so a guess by the model is never stated back to the employee."""
        return self._result(Reply("thread", CLARIFY_REPLY), "asked for more detail", policy.CLARIFY)

    def pause_for_approval(self, reason: str) -> Result:
        """Create the approval item and save a paused run with it. Nothing reaches the
        model until the approver decides; Gateway.resume() then starts the loop."""
        from .. import approvals

        aid, reply, prop = approvals.intake(
            self.env, self.screen.category, self.gw, self.gw.store, self.screen.rules_found_category
        )
        self.approval_id = aid
        self.gw.store.save_run(
            aid,
            self.env.request_id,
            messages=self.messages,
            facts=asdict(self.facts),
            screen=self.screen.summary(),
            pending_tool=False,
        )
        self.gw.store.event(
            "agent_paused",
            actor="gateway",
            request_id=self.env.request_id,
            approval_id=aid,
            reason=reason[:200],
        )
        return self._result(
            reply,
            f"sent for approval ({prop.kind})",
            policy.HUMAN_REVIEW,
            aid,
            proposal={
                "kind": prop.kind,
                "summary": prop.summary,
                "notes": prop.notes,
                "calls": len(prop.calls),
            },
        )

    def finish(self, raw: str) -> Result:
        """Check the model's final result. Nothing it wrote leaves unless it passes."""
        sources = "\n".join([self.gw.policies, self.env.text, self.env.last_reply, self.env.received_at, *self.facts.tool_outputs])
        res, problems = verify_result(raw, self.facts, sources, self.gw.policies)
        if res is None:
            self.gw.store.event(
                "agent_result_rejected",
                actor="gateway",
                request_id=self.env.request_id,
                problems=problems,
                raw=raw[:800],
            )
            extra: dict[str, Any] = dict(agent_status="rejected", problems=problems, agent_result=raw[:800])
            if self.resumed:
                return self._result(
                    Reply("dm", self.decision_text),
                    "decision sent; agent reply rejected",
                    policy.HUMAN_REVIEW,
                    **extra,
                )
            if self.facts.handoffs == 0:
                tools.hand_off(self, self.env.text, "agent result rejected: " + "; ".join(problems))
            return self._result(Reply("thread", SAFE_REPLY), "agent result rejected; handed off", **extra)

        # Anything drawn from a record, or about an approval, goes by direct message (policy 4).
        vis: Literal["dm", "thread"] = "dm" if (self.facts.own_record_read or self.resumed) else "thread"
        outcome = {
            "answered": "answered",
            "ticket_opened": "ticket opened",
            "handed_off": "handed off",
            "declined": "declined (out of scope)",
        }[res["status"]]
        return self._result(
            Reply(vis, res["reply"].strip()),
            outcome,
            policy.HUMAN_REVIEW if self.resumed else policy.AGENT,
            agent_status=res["status"],
            agent_result=raw[:800],
        )

    def fail(self, reason: str) -> Result:
        """No model: the loop can't run or finish. Fail safe."""
        if self.resumed:
            return self._result(
                Reply("dm", self.decision_text), f"decision sent; {reason}", policy.HUMAN_REVIEW
            )
        if reason == "agent disabled":
            return self._result(None, "agent disabled")
        tools.hand_off(self, self.env.text, reason)
        return self._result(
            Reply("thread", UNAVAILABLE_REPLY), f"{reason}; handed off", agent_status="handed_off"
        )
