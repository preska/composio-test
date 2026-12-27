"""Shows how one request was classified and routed, in the terminal or in Slack."""

from __future__ import annotations

from .envelope import Envelope, Outcome


def fields(o: Outcome) -> list[tuple[str, str]]:
    c = o.detail["classification"]
    routing = o.detail.get("routing") or {}
    conf = c["confidence"]
    source = "set in the rule" if c["method"] == "Rules" else "model's own estimate"
    return [
        ("Method", f"{c['method']}: {c['why']}"),
        ("Matched rule", c["matched_rule"] or "none"),
        ("Domain", c["domain"]),
        ("Intent", c["intent"]),
        ("Execution type", c["execution_type"]),
        ("Selected agent", " + ".join(routing.get("target_agents", [o.route]))),
        ("Confidence", "not reported" if conf is None else f"{conf:.0%} ({source})"),
        ("Routed because", routing.get("reason", "")),
    ]


def render(env: Envelope, o: Outcome) -> str:
    rows = [("Request", env.text.replace("\n", " / ")), *fields(o), ("Result", o.result), ("Response", o.reply.text if o.reply else "none")]
    return "\n".join(f"  {name:<15} {value}" for name, value in rows)


def slack_blocks(o: Outcome) -> list[dict]:
    """The request and the reply are already in the channel, so only the decision is shown."""
    text = "  ·  ".join(f"*{name}:* {value}" for name, value in fields(o))
    return [{"type": "context", "elements": [{"type": "mrkdwn", "text": text}]}]
