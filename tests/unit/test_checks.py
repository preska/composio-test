"""Checks on the agent's final structured result."""

import json

import pytest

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


def _reply(text, policies=""):
    raw = json.dumps({"status": "answered", "reply": text})
    return verify_result(raw, RunFacts(), text, policies)  # the numbers have a source, so only leaks can fail


@pytest.mark.parametrize(
    "text,kind",
    [
        ("Their number is 415-555-0142.", "[phone number]"),
        ("Write to maya@example.com.", "[email]"),
        ("Your ID is 123-45-6789.", "[id number]"),
        ("It goes to account 12345678.", "[account number]"),
        ("We have you at 12 Test Street, Portland, OR 97201.", "[street address]"),
    ],
)
def test_a_reply_with_personal_details_is_held_back(text, kind):
    res, problems = _reply(text)
    assert res is None and kind in problems[0]
    assert text.split()[-1].strip(".") not in problems[0]  # the log says what kind, not what it was


def test_contacts_in_the_policies_and_ticket_links_are_allowed():
    assert _reply("Write to it@example.com.", "Contact: it@example.com")[0]
    assert _reply("Opened https://github.com/acme/tickets/issues/123456789 for you.")[0]
