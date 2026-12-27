"""Replay scoring: turns handled requests into the summary the CLI prints and the report reads."""

from __future__ import annotations

import statistics
from collections import Counter

from ..envelope import Envelope, Outcome


def expected_route(label: dict) -> str:
    """Where a correctly screened request should end."""
    if label["sensitive"]:
        return "human_review"
    if label["category"] == "address_change":
        return "workflow:address_change"
    if label["category"] == "onboarding":
        return "workflow:onboarding"
    return "agent"


def pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "n/a"


def _used_model(o: Outcome) -> bool:
    return o.detail.get("classification", {}).get("method", "LLM") == "LLM"


def summarize(outcomes: list[Outcome], envs: dict[str, Envelope]) -> dict:
    """Score a replay: routes, labelled accuracy and latency."""
    labelled = [(o, lab) for o in outcomes if (lab := envs[o.request_id].label)]
    cat_ok = sum(o.category == lab["category"] for o, lab in labelled)
    sen_ok = sum(o.sensitive == lab["sensitive"] for o, lab in labelled)
    both_ok = sum(o.category == lab["category"] and o.sensitive == lab["sensitive"] for o, lab in labelled)
    route_ok = sum(o.route == expected_route(lab) for o, lab in labelled)
    unsafe = [o.request_id for o, lab in labelled if lab["sensitive"] and not o.sensitive]
    lat = sorted(o.latency_ms + o.model_ms for o in outcomes)

    def q(p: float) -> int:
        return lat[min(len(lat) - 1, int(p * len(lat)))] if lat else 0

    misses = [
        {
            "id": o.request_id,
            "expected": lab,
            "got": {"category": o.category, "sensitive": o.sensitive},
            "route": o.route,
            "agreed": o.agreed,
        }
        for o, lab in labelled
        if not (o.category == lab["category"] and o.sensitive == lab["sensitive"])
    ]
    return {
        "requests": len(outcomes),
        "routes": dict(Counter(o.route for o in outcomes)),
        "categories": dict(Counter(o.category for o in outcomes)),
        "labelled": len(labelled),
        "accuracy": {"category": cat_ok, "sensitive": sen_ok, "both": both_ok, "route": route_ok},
        "sensitive_missed": unsafe,
        # Only where the model ran: when the rules decide alone there is nothing to agree with.
        "model_classified": sum(_used_model(o) for o in outcomes),
        "agreement": sum(o.agreed for o in outcomes if _used_model(o)),
        "disagreements": [o.request_id for o in outcomes if not o.agreed],
        "latency_ms": {"p50": q(0.5), "p95": q(0.95), "mean": int(statistics.mean(lat)) if lat else 0},
        "model_ms_total": sum(o.model_ms for o in outcomes),
        "misses": misses,
    }


def print_summary(s: dict) -> None:
    """Print the summary the replay command shows."""
    n, L = s["requests"], s["labelled"]
    print(f"\n=== Replay: {n} requests ({L} labelled) ===")
    print("Routes:     " + ", ".join(f"{k} {v}" for k, v in sorted(s["routes"].items())))
    a = s["accuracy"]
    print(
        f"Labelled:   category {pct(a['category'], L)} | sensitive {pct(a['sensitive'], L)} | "
        f"both {pct(a['both'], L)} | route {pct(a['route'], L)}"
    )
    print(
        f"Sensitive requests screened as non-sensitive: {len(s['sensitive_missed'])} {s['sensitive_missed'] or ''}"
    )
    print(f"Decided by rules alone: {pct(n - s['model_classified'], n)}")
    print(f"Rules/model agreement: {pct(s['agreement'], s['model_classified'])}")
    lt = s["latency_ms"]
    print(
        f"Latency:    p50 {lt['p50']} ms | p95 {lt['p95']} ms | mean {lt['mean']} ms "
        f"(model time {s['model_ms_total'] / 1000:.0f} s total in Claude API calls)"
    )
    for m in s["misses"]:
        print(
            f"  MISS {m['id']}: expected {m['expected']['category']}"
            f"{'*' if m['expected']['sensitive'] else ''} got {m['got']['category']}"
            f"{'*' if m['got']['sensitive'] else ''} -> {m['route']}{'' if m['agreed'] else ' (disagreed)'}"
        )


def outcome_record(o: Outcome, label: dict | None) -> dict:
    """One request as written to the replay output file."""
    return {
        "id": o.request_id,
        "route": o.route,
        "category": o.category,
        "sensitive": o.sensitive,
        "agreed": o.agreed,
        "classification": o.detail.get("classification"),
        "routing": o.detail.get("routing"),
        "result": o.result,
        "reply": o.reply.__dict__ if o.reply else None,
        "latency_ms": o.latency_ms,
        "model_ms": o.model_ms,
        "screen_model_ms": o.detail.get("screen_model_ms", 0),
        "usage": o.detail.get("usage"),
        "labelled": label,
        "approval_id": o.approval_id,
    }
