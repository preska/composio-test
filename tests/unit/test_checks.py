"""Checks on the agent's final structured result."""

import json

from helpdesk.gateway.checks import RunFacts, verify_result
from helpdesk.gateway.session import policy_text


def test_verify_result_rejects_invented_numbers():
    facts = RunFacts()
    ok, problems = verify_result(
        json.dumps({"status": "answered", "reply": "You get 20 PTO days."}), facts, policy_text()
    )
    assert ok and not problems
    bad, problems = verify_result(
        json.dumps({"status": "answered", "reply": "Stipend is $750 a year."}), facts, policy_text()
    )
    assert bad is None and "$750" in problems[0]


def test_verify_result_rejects_malformed_output():
    assert verify_result("not json", RunFacts(), "")[0] is None
    assert verify_result(json.dumps({"status": "done", "reply": "x"}), RunFacts(), "")[0] is None
    assert verify_result(json.dumps({"status": "answered", "reply": ""}), RunFacts(), "")[0] is None
