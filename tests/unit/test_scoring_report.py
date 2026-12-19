"""Replay scoring and the results report."""

import json

from helpdesk.envelope import Envelope, Outcome
from helpdesk.replay.report import write_report
from helpdesk.replay.scoring import expected_route, outcome_record, summarize


def _env(rid, label=None):
    e = Envelope(rid, "test", "#c", "E1010", "@a", "2026-12-10T10:00:00-08:00", "hi")
    e.label = label
    return e


def _outcomes():
    usage = {
        "screen": {"calls": 1, "prompt_tokens": 100, "output_tokens": 5},
        "agent": {"calls": 2, "prompt_tokens": 900, "output_tokens": 40},
    }
    return [
        Outcome(
            "r1",
            "agent",
            "policy_question",
            False,
            True,
            None,
            latency_ms=10,
            model_ms=1000,
            detail={"usage": usage},
        ),
        Outcome(
            "r2",
            "human_review",
            "pay_change",
            True,
            True,
            None,
            approval_id="apr_1",
            latency_ms=12,
            model_ms=200,
        ),
        Outcome(
            "r3",
            "agent",
            "out_of_scope",
            False,
            False,
            None,
            latency_ms=9,
            model_ms=500,
            detail={"usage": usage},
        ),
    ]


def test_expected_route():
    assert expected_route({"category": "pay_change", "sensitive": True}) == "human_review"
    assert expected_route({"category": "address_change", "sensitive": False}) == "workflow:address_change"
    assert expected_route({"category": "laptop_issue", "sensitive": False}) == "agent"


def test_summarize_scores_labelled_requests():
    envs = {
        "r1": _env("r1", {"category": "policy_question", "sensitive": False}),
        "r2": _env("r2", {"category": "pay_change", "sensitive": True}),
        "r3": _env("r3", {"category": "payroll_question", "sensitive": False}),
    }
    s = summarize(_outcomes(), envs)
    assert s["routes"] == {"agent": 2, "human_review": 1}
    assert s["accuracy"] == {"category": 2, "sensitive": 3, "both": 2, "route": 3}
    assert [m["id"] for m in s["misses"]] == ["r3"] and s["disagreements"] == ["r3"]


def test_report_shows_routes_and_the_all_agent_estimate(tmp_path, monkeypatch):
    monkeypatch.setattr("helpdesk.replay.report.ROOT", tmp_path)
    envs = {o.request_id: _env(o.request_id) for o in _outcomes()}
    run = {
        "run_at": "2026-12-19T00:00:00+00:00",
        "model": "test",
        "summary": summarize(_outcomes(), envs),
        "outcomes": [outcome_record(o, None) for o in _outcomes()],
    }
    (tmp_path / "run.json").write_text(json.dumps(run))
    md = write_report(tmp_path / "run.json", tmp_path / "out.md").read_text()
    assert "| `human_review` | 1 |" in md and "| **Total** | **3** |" in md
    assert "All-agent (3 requests)" in md
