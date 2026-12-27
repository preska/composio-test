"""The request router: which route and which agent handle a request, and what they may do.

Classification (screen.py) says what a request is; this module decides, in code, where it
goes. The agent never chooses its own route. The first rule that applies wins:

  human_review              sensitive, the sender can't be verified, or the model
                            classifier can't be reached: the loop starts
                            paused at an approval item; no model runs until it's decided
  workflow:address_change   the rules and the model both say address_change: fixed code runs
  workflow:onboarding       both say onboarding: fixed code gives the People team and IT
                            their tasks
  clarify                   the model isn't confident and no rule backs it up: ask the
                            employee, once
  agent                     everything else: the HR, IT, HR + IT or General agent, by domain

Each agent has its own guardrail policy (AGENTS): the tools it holds, none of which writes a
record, how often it may call each, and how many turns it gets. A tool the session doesn't
hold, or a call over its limit, is denied and logged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .screen import Screen
from .taxonomy import CROSS, GENERAL, HR, IT

HUMAN_REVIEW, WORKFLOW, AGENT = "human_review", "workflow:address_change", "agent"
ONBOARDING, CLARIFY = "workflow:onboarding", "clarify"
ALLOW, DENY = "allow", "deny"


@dataclass(frozen=True)
class Guardrails:
    """One agent's own guardrail policy. The shared checks around it (identity, screening,
    authorization, approval, the reply check, the audit log) are the same for every agent."""

    agents: tuple[str, ...]
    tools: dict[str, int] = field(default_factory=dict)  # the tools it holds, and most calls of each per request
    max_turns: int = 1  # model turns with tools; after that none are offered


# To add an agent: an entry here, its instructions in agent.py ROLES, and a domain in taxonomy.py.
AGENTS: dict[str, Guardrails] = {
    HR: Guardrails(("HR Agent",), {"get_record": 3, "get_pto_balance": 1, "hand_off_to_people_team": 1}, 4),
    IT: Guardrails(("IT Agent",), {"open_it_ticket": 1, "hand_off_to_people_team": 1}, 3),
    GENERAL: Guardrails(("General Agent",), {"hand_off_to_people_team": 1}, 2),
}
# A cross-functional request gets one session with both agents' roles and tools.
AGENTS[CROSS] = Guardrails(
    AGENTS[HR].agents + AGENTS[IT].agents,
    {**AGENTS[HR].tools, **AGENTS[IT].tools},
    max(AGENTS[HR].max_turns, AGENTS[IT].max_turns),
)


@dataclass(frozen=True)
class Routing:
    route: str
    targets: tuple[str, ...]  # who handles it
    reason: str
    domain: str = GENERAL  # which agent's instructions the session uses
    guardrails: Guardrails = Guardrails(())  # the agent's own policy; no tools on the other routes

    @property
    def target(self) -> str:
        return " + ".join(self.targets)


def route(screen: Screen) -> Routing:
    """Fails safe: the rules or the model can send a request to review. So can
    losing the model when it was needed: the rules alone can miss a sensitive request."""
    if screen.sensitive:
        return Routing(HUMAN_REVIEW, ("Human review",), "sensitive request, or sender not verified")
    if screen.model_failed:
        return Routing(HUMAN_REVIEW, ("Human review",), "classifier unavailable")
    if screen.category == "address_change" and screen.agreed:
        return Routing(WORKFLOW, ("Address workflow",), "rules and model agree")
    if screen.category == "onboarding" and screen.agreed:
        return Routing(ONBOARDING, ("HR", "IT"), "rules and model agree")
    if screen.unsure and not screen.follow_up:
        return Routing(CLARIFY, ("Clarifying question",), f"confidence below {screen.min_model_confidence:.0%}")
    domain = screen.classification()["domain"]
    return Routing(AGENT, AGENTS[domain].agents, f"domain is {domain}", domain, AGENTS[domain])


def decide(guardrails: Guardrails, name: str, attempts: dict[str, int]) -> tuple[str, str]:
    """ALLOW or DENY for one tool call, and the reason if denied. Counts the attempt."""
    if name not in guardrails.tools:
        return DENY, f"{name or 'that tool'} is not available for this request"
    attempts[name] = attempts.get(name, 0) + 1
    limit = guardrails.tools[name]
    if attempts[name] > limit:
        return DENY, f"tool budget: at most {limit} {name} call(s) per request"
    return ALLOW, ""
