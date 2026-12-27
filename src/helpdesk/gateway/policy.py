"""Gateway policy: the route for each request, and what the agent may do on its route.

The route is chosen by code when a session opens, from the screen result (screen.py).
The agent never chooses it:

  human_review              sensitive, the sender can't be verified, or the model
                            classifier can't be reached: the loop starts
                            paused at an approval item; no model runs until it's decided
  workflow:address_change   both classifiers say address_change: fixed code runs, no model
  agent                     everything else, including requests the classifiers disagree on

On the agent route the session holds three tools, none of which writes a record. Each
tool call is allowed or denied. A tool the session doesn't hold, or a call over its
budget, is denied and logged. The model gets MAX_MODEL_TURNS turns with tools; after
that the gateway stops offering any.
"""

from __future__ import annotations

from .screen import Screen

HUMAN_REVIEW, WORKFLOW, AGENT = "human_review", "workflow:address_change", "agent"
ALLOW, DENY = "allow", "deny"

AGENT_TOOLS = ("get_record", "open_it_ticket", "hand_off_to_people_team")
MAX_MODEL_TURNS = 4
# Most calls of each tool one request may make; anything beyond is refused and logged.
TOOL_BUDGET = {"get_record": 3, "open_it_ticket": 1, "hand_off_to_people_team": 1}


def route(screen: Screen) -> str:
    """The initial route. Fails safe: either classifier can send a request to review, and
    so does losing one, because the keyword rules alone can miss a sensitive request."""
    if screen.sensitive or screen.model_failed:
        return HUMAN_REVIEW
    if screen.category == "address_change" and screen.agreed:
        return WORKFLOW
    return AGENT


def decide(tools: tuple[str, ...], name: str, attempts: dict[str, int]) -> tuple[str, str]:
    """ALLOW or DENY for one tool call, and the reason if denied. Counts the attempt."""
    if name not in tools:
        return DENY, f"{name or 'that tool'} is not available for this request"
    attempts[name] = attempts.get(name, 0) + 1
    if attempts[name] > TOOL_BUDGET[name]:
        return DENY, f"tool budget: at most {TOOL_BUDGET[name]} {name} call(s) per request"
    return ALLOW, ""
