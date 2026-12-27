"""Results report, built only from a replay output file so anyone can regenerate it.

python -m helpdesk replay --save      # writes data/replay_latest.json (+ evidence/)
python -m helpdesk report             # writes reports/results.md
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from ..config import ROOT, rel

# List prices in USD per million tokens (input, output). Every input token is priced
# at the base rate, cache reads and writes included. Unknown models are priced as
# Claude Opus 5.5, the most expensive listed.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),  # prompts up to 100,000 tokens
}
DEFAULT_PRICED = "claude-opus-5-5"
PRICE_SRC = "https://platform.claude.com/docs/en/about-claude/pricing"


def _q(vals: list[int], p: float) -> int:
    v = sorted(vals)
    return v[min(len(v) - 1, int(p * len(v)))] if v else 0


def _tok(u: dict | None, part: str) -> int:
    if not u or not u.get(part):
        return 0
    return u[part]["prompt_tokens"] + u[part]["output_tokens"]


def _calls(u: dict | None, part: str) -> int:
    return (u or {}).get(part, {}).get("calls", 0)


def write_report(source: Path, out: Path | None = None) -> Path:
    run = json.loads(source.read_text())
    s, outs = run["summary"], run["outcomes"]
    n, L = s["requests"], s["labelled"]
    a = s["accuracy"]
    lines: list[str] = []
    w = lines.append

    req_file = run.get("source", "sample-data/requests.jsonl")
    held_out = "holdout" in req_file
    w("# Results: held-out check" if held_out else "# Results: sample replay")
    w("")
    w(
        f"This report is generated from `{rel(source)}`. Run time: {run['run_at']}. "
        f"Model: `{run.get('model') or 'none (rules only)'}`."
    )
    w("")
    if held_out:
        w(
            f"Requests: `{req_file}`. To regenerate it, run `python -m helpdesk replay --file {req_file} --save "
            f"&& python -m helpdesk report --from data/holdout_latest.json --out reports/holdout.md`."
        )
    else:
        w("To regenerate it, run `python -m helpdesk replay --save && python -m helpdesk report`.")
    w("")
    w(
        "The replay runs in log-only mode: the gateway authorizes and records "
        "each tool call with its acting user, but does not send it to Composio, so no sheet or "
        "ticket is modified. Live runs through Composio are in `evidence/`."
    )
    w("")

    # ---------------------------------------------------------- routes
    w("## Routes")
    w("")
    w(
        "The gateway assigns each request one route in code. The rule is in the "
        "[architecture document](../docs/architecture.md#how-requests-are-routed)."
    )
    w("")
    w("| Route | Requests |")
    w("|---|---:|")
    for k, v in sorted(s["routes"].items(), key=lambda x: -x[1]):
        w(f"| `{k}` | {v} |")
    w(f"| **Total** | **{n}** |")
    w("")
    w("| Category (as screened) | Requests |")
    w("|---|---:|")
    for k, v in sorted(s["categories"].items(), key=lambda x: -x[1]):
        w(f"| {k} | {v} |")
    w("")

    # ---------------------------------------------------------- accuracy
    w(f"## Accuracy on the {L} labelled requests")
    w("")
    w("| Measure | Result |")
    w("|---|---|")
    pct = lambda x: f"{x}/{L} ({100 * x / L:.0f}%)" if L else "n/a"
    w(f"| Category | {pct(a['category'])} |")
    w(f"| Sensitive flag | {pct(a['sensitive'])} |")
    w(f"| Both | {pct(a['both'])} |")
    w(
        f"| Route (expected: human review if sensitive; address workflow if `address_change`; otherwise agent) | {pct(a['route'])} |"
    )
    w(f"| Sensitive requests screened as non-sensitive | {len(s['sensitive_missed'])} |")
    by_model = s.get("model_classified", n)
    w(f"| Classified by the rules alone, without the model (all {n} requests) | {n - by_model}/{n} |")
    w(f"| Rules and model chose the same category, where both ran | {s['agreement']}/{by_model} |")
    w("")
    if s["misses"]:
        w("Misses:")
        w("")
        for m in s["misses"]:
            w(
                f"- `{m['id']}`: expected {m['expected']['category']}, got {m['got']['category']} → `{m['route']}`"
            )
        w("")
    if held_out:
        w(
            "These messages were written by a separate agent that was given only the category "
            "definitions, policies and roster, not the screen's rules or the 100 sample messages. "
            "The set is no longer fully unseen: when the rules became the first step, one keyword "
            "(\"locked out\") was removed after a comparison that included `hold_014`. With that keyword, "
            "`hold_014` would be a category miss; its route would be the same."
        )
    else:
        w(
            "These scores are optimistic: the keyword rules were written after reading the 100 sample "
            "messages. [`holdout.md`](holdout.md) checks messages written separately from the rules."
        )
    w("")
    w(
        "The rules and the model chose different categories for these requests, which are the ones "
        f"to review by hand: {', '.join(f'`{d}`' for d in s['disagreements']) or 'none'}."
    )
    w("")

    # Unlabelled requests sent to review that look harmless
    over = [
        o
        for o in outs
        if not o.get("labelled")
        and o["route"] == "human_review"
        and o["category"] in ("leave_request", "pay_change", "multi_intent", "bank_details_change")
        and not o["agreed"]
    ]
    if over:
        w(
            "These unlabelled requests went to human review because only one classifier marked them "
            "sensitive: " + ", ".join(f"`{o['id']}`" for o in over) + ". They appear to be "
            "harmless questions, so this routing costs reviewer time without protecting data."
        )
        w("")

    # ---------------------------------------------------------- latency
    lat = [o["latency_ms"] + o["model_ms"] for o in outs]
    w("## Latency")
    w("")
    w(
        "Latency per request, from receipt to reply: processing time plus the time each Claude API "
        "call took (cached responses keep their original model time). "
        f"Model: `{run.get('model')}`."
    )
    w("")
    w("| Route | p50 | p95 | mean |")
    w("|---|---:|---:|---:|")
    by_route: dict[str, list[int]] = {}
    for o in outs:
        by_route.setdefault(o["route"], []).append(o["latency_ms"] + o["model_ms"])
    for r, v in sorted(by_route.items()):
        w(f"| `{r}` | {_q(v, 0.5)} ms | {_q(v, 0.95)} ms | {int(statistics.mean(v))} ms |")
    w(f"| **All** | {_q(lat, 0.5)} ms | {_q(lat, 0.95)} ms | {int(statistics.mean(lat))} ms |")
    w("")

    # ---------------------------------------------------------- cost
    screen_tok = sum(_tok(o.get("usage"), "screen") for o in outs)
    agent_tok = sum(_tok(o.get("usage"), "agent") for o in outs)
    screen_calls = sum(_calls(o.get("usage"), "screen") for o in outs)
    agent_calls = sum(_calls(o.get("usage"), "agent") for o in outs)
    screen_ms = sum(o.get("screen_model_ms", 0) for o in outs)
    total_tok = screen_tok + agent_tok
    total_ms = sum(o["model_ms"] for o in outs)

    w("## Cost")
    w("")
    priced = run.get("model") if run.get("model") in PRICES else DEFAULT_PRICED
    p_in_usd, p_out_usd = PRICES[priced]
    w("Responses served from the replay's cache cost nothing.")
    w("")
    w("| | Model calls | Tokens (prompt + output) | Model time |")
    w("|---|---:|---:|---:|")
    n_agent = sum(o["route"] == "agent" for o in outs)
    w(f"| LLM classifier ({by_model} requests) | {screen_calls} | {screen_tok:,} | {screen_ms / 1000:.0f} s |")
    w(
        f"| Agent loops ({n_agent} agent-route requests) | {agent_calls} | {agent_tok:,} | {(total_ms - screen_ms) / 1000:.0f} s |"
    )
    w(f"| **Total** | {screen_calls + agent_calls} | **{total_tok:,}** | **{total_ms / 1000:.0f} s** |")
    w("")
    w("### Cost per request")
    w("")
    w("| Route | Requests | Model calls per request | Tokens per request | Model time per request |")
    w("|---|---:|---:|---:|---:|")
    groups: dict[str, list[dict]] = {}
    for o in outs:
        groups.setdefault(o["route"], []).append(o)
    for r_name, g in sorted(groups.items()) + [("**All**", outs)]:
        k = len(g)
        calls_pr = sum(_calls(o.get("usage"), "screen") + _calls(o.get("usage"), "agent") for o in g) / k
        tok_pr = sum(_tok(o.get("usage"), "screen") + _tok(o.get("usage"), "agent") for o in g) / k
        ms_pr = sum(o["model_ms"] for o in g) / k
        label = r_name if r_name.startswith("**") else f"`{r_name}`"
        w(f"| {label} | {k} | {calls_pr:.1f} | {tok_pr:,.0f} | {ms_pr / 1000:.2f} s |")
    w("")

    # ---------------------------------------------------------- comparison with all-agent
    def _part(o: dict, part: str, kind: str) -> int:
        return ((o.get("usage") or {}).get(part) or {}).get(kind, 0)

    agent_outs = [o for o in outs if o["route"] == "agent"]
    p_in = sum(_part(o, pt, "prompt_tokens") for o in outs for pt in ("screen", "agent"))
    p_out = sum(_part(o, pt, "output_tokens") for o in outs for pt in ("screen", "agent"))
    # Every request sent to the agent: the agent route's average agent tokens, for all n
    # requests, with no screen. Sensitive requests would then also reach a model with tools.
    a_in = statistics.mean(_part(o, "agent", "prompt_tokens") for o in agent_outs) if agent_outs else 0
    a_out = statistics.mean(_part(o, "agent", "output_tokens") for o in agent_outs) if agent_outs else 0
    a_ms = (
        statistics.mean(o["model_ms"] - o.get("screen_model_ms", 0) for o in agent_outs) if agent_outs else 0
    )
    usd = lambda i, o_: (i * p_in_usd + o_ * p_out_usd) / 1_000_000
    ours, all_ag = usd(p_in, p_out), usd(n * a_in, n * a_out)
    w("### Compared with sending every request to the agent (estimate)")
    w("")
    w(
        f"The all-agent figure assumes every request costs what an agent-route request cost here: "
        f"{a_in:,.0f} input and {a_out:,.0f} output tokens and {a_ms / 1000:.1f} s of model time, "
        f"times {n}, with no classifier. Prices are the list price for `{priced}`, "
        f"${p_in_usd:.2f} per million input tokens and ${p_out_usd:.2f} per million output tokens "
        f"({PRICE_SRC})."
    )
    w("")
    w(f"| | Input tokens | Output tokens | Model time | Calculation | Cost at `{priced}` list prices |")
    w("|---|---:|---:|---:|---|---:|")
    w(
        f"| This design ({n} requests) | {p_in:,} | {p_out:,} | {total_ms / 1000:.0f} s | "
        f"({p_in:,} × ${p_in_usd:.2f} + {p_out:,} × ${p_out_usd:.2f}) ÷ 1M | **${ours:.4f}** |"
    )
    w(
        f"| All-agent ({n} requests) | {n * a_in:,.0f} | {n * a_out:,.0f} | {n * a_ms / 1000:.0f} s | "
        f"{n} × ({a_in:,.0f} × ${p_in_usd:.2f} + {a_out:,.0f} × ${p_out_usd:.2f}) ÷ 1M | **${all_ag:.4f}** |"
    )
    w(
        f"| Per request, this design | {p_in / n:,.0f} | {p_out / n:,.0f} | {total_ms / n / 1000:.1f} s | | **${ours / n:.6f}** |"
    )
    w(
        f"| Per request, all-agent | {a_in:,.0f} | {a_out:,.0f} | {a_ms / 1000:.1f} s | | **${all_ag / n:.6f}** |"
    )
    w("")
    w(
        "Token counts are the API's own usage figures. Every input token is priced at the base "
        "rate: cache reads cost less than that and cache writes more, so these are estimates."
    )
    w("")
    # ---------------------------------------------------------- identity map
    im = run.get("identity_map")
    if im:
        w("## Identity mapping")
        w("")
        w(
            f"The requests come from {len(im['senders'])} employees, but only four identities have Composio "
            "connections: Employee A, Employee B, the HR admin and `ticket_bot`. The replay "
            "authorizes each call as the real sender, then records which connected test account "
            "would run it. " + im["rule"]
        )
        w("")
        w("| Test account | Tool calls it would run |")
        w("|---|---:|")
        for acct, cnt in im["tool_calls_by_account"].items():
            w(f"| `{acct}` | {cnt} |" if acct != "-" else f"| refused before execution | {cnt} |")
        w("")
        w("<details><summary>Sender to test account</summary>")
        w("")
        w("| Sender | Test account |")
        w("|---|---|")
        for snd, acct in im["senders"].items():
            w(f"| `{snd}` | `{acct}` |")
        w("")
        w("</details>")
        w("")

    # ---------------------------------------------------------- per request
    w("## Every request")
    w("")
    w(
        "Key: `*` marks a sensitive request. `~` marks a request where the rules and the model "
        "chose different categories. The Label column shows the expected category for labelled "
        "requests."
    )
    w("")
    w("| Request | Path | Category | Label | Result |")
    w("|---|---|---|---|---|")
    for o in outs:
        lab = o.get("labelled")
        lab_s = (lab["category"] + ("*" if lab["sensitive"] else "")) if lab else ""
        w(
            f"| `{o['id']}` | `{o['route']}` | {o['category']}{'*' if o['sensitive'] else ''}"
            f"{' ~' if not o['agreed'] else ''} | {lab_s} | {o['result']} |"
        )
    w("")

    out = out or ROOT / "reports" / "results.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    return out
