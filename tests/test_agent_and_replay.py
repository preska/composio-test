"""Agent limits, structured-result checks, identity mapping and workflow failure handling.

The agent tests use a scripted model, so they don't depend on Ollama.
"""

import json

import pytest

from helpdesk.agent import Agent, RunFacts, policy_text, verify_result
from helpdesk.config import load_settings
from helpdesk.envelope import Envelope
from helpdesk.gateway import Gateway, ToolResult
from helpdesk.llm import ChatResult
from helpdesk.roster import Roster
from helpdesk.store import Store
from helpdesk.workflows import address

A, B = "E1010", "E1030"


class ScriptedModel:
    """Returns the given messages in order, one per chat() call."""

    def __init__(self, *messages):
        self.messages = list(messages)

    def chat(self, msgs, **kw):
        return ChatResult(self.messages.pop(0), 1, 0, 0, True)


def tool_call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


def final(status, reply):
    return {"role": "assistant", "content": json.dumps({"status": status, "reply": reply})}


@pytest.fixture
def setup():
    s = load_settings(dry_run=True, record_sheets={A: "sheetA", B: "sheetB"}, master_sheet="master",
                      tickets_repo="acme/helpdesk", ticket_bot="ticket_bot")
    store = Store(":memory:")
    ro = Roster()
    return s, store, ro, Gateway(s, store, ro)


def env_for(text, emp=A):
    ro = Roster()
    return ro.enrich(Envelope("t1", "test", "#c", emp, ro.get(emp)["slack_handle"],
                              "2026-12-10T10:00:00-08:00", text))


# ------------------------------------------------------------ agent limits
def test_agent_cannot_read_another_employees_record(setup):
    s, store, ro, gw = setup
    llm = ScriptedModel(tool_call("get_record", employee_id=B, field="location"),
                        {"role": "assistant", "content": "I can't share that."},
                        final("answered", "I can only look up your own record."))
    reply, result, detail, _ = Agent(llm, gw, store).run(env_for("where is E1030 based?"))
    assert detail["refused"] == [f"get_record({B}, location)"]
    assert "refused" in result
    denied = store.db.execute("SELECT acting_user, status FROM tool_calls").fetchall()
    assert [tuple(r) for r in denied] == [(A, "denied")]  # ran as the requester, and was refused
    assert store.db.execute("SELECT COUNT(*) FROM events WHERE event='agent_action_refused'").fetchone()[0] == 1


def test_agent_reads_own_record_and_replies_by_dm(setup):
    s, store, ro, gw = setup
    llm = ScriptedModel(tool_call("get_record", employee_id=A, field="department"),
                        {"role": "assistant", "content": "You're in Customer Success."},
                        final("answered", "You're in Customer Success."))
    reply, result, detail, _ = Agent(llm, gw, store).run(env_for("which department am I in?"))
    assert reply.visibility == "dm" and result == "answered"


def test_false_ticket_claim_is_rejected_and_handed_off(setup):
    s, store, ro, gw = setup
    llm = ScriptedModel({"role": "assistant", "content": "Ticket opened."},
                        final("ticket_opened", "I've opened a ticket for you."))
    reply, result, detail, _ = Agent(llm, gw, store).run(env_for("my laptop is broken"))
    assert detail["agent_status"] == "rejected"
    assert "claims a ticket was opened" in detail["problems"][0]
    assert "People team" in reply.text  # safe reply, not the model's text
    assert store.db.execute("SELECT COUNT(*) FROM approvals WHERE kind='handoff'").fetchone()[0] == 1


# ------------------------------------------------------------ result checks
def test_verify_result_rejects_invented_numbers():
    facts = RunFacts()
    ok, problems = verify_result(json.dumps({"status": "answered", "reply": "You get 20 PTO days."}),
                                 facts, policy_text())
    assert ok and not problems
    bad, problems = verify_result(json.dumps({"status": "answered", "reply": "Stipend is $750 a year."}),
                                  facts, policy_text())
    assert bad is None and "$750" in problems[0]


def test_verify_result_rejects_malformed_output():
    assert verify_result("not json", RunFacts(), "")[0] is None
    assert verify_result(json.dumps({"status": "done", "reply": "x"}), RunFacts(), "")[0] is None
    assert verify_result(json.dumps({"status": "answered", "reply": ""}), RunFacts(), "")[0] is None


# ------------------------------------------------------------ identity mapping
def test_replay_maps_every_sender_to_a_connected_test_account():
    s = load_settings(map_identities=True, employee_a=A, employee_b=B, hr_approver="E1005",
                      it_approver="E1006", ticket_bot="ticket_bot")
    ids = [r["employee_id"] for r in Roster().rows]
    accounts = {s.test_account_for(e, ids) for e in ids}
    assert accounts == {A, B, "E1005"}
    assert s.test_account_for(A, ids) == A and s.test_account_for("E1006", ids) == "E1005"
    assert s.test_account_for("ticket_bot", ids) == "ticket_bot"


def test_mapped_call_is_authorized_as_sender_and_logged_with_test_account(setup):
    s, store, ro, _ = setup
    from dataclasses import replace
    s = replace(s, map_identities=True, employee_a=A, employee_b=B)
    gw = Gateway(s, store, ro)
    gw.call(acting_user="E1059", tool="GOOGLESHEETS_VALUES_GET", request_id="t",
            args={"spreadsheet_id": s.record_sheet_for("E1059"), "range": "A1:Z2"})
    row = store.db.execute("SELECT acting_user, composio_user FROM tool_calls").fetchone()
    assert row[0] == "E1059" and row[1] in (A, B)


# ------------------------------------------------------------ workflow failures
def test_address_write_failure_is_not_confirmed(setup):
    s, store, ro, gw = setup
    real = gw._simulate
    gw._simulate = lambda tool, args: (ToolResult(False, None, "dry", error="quota exceeded")
                                       if tool == "GOOGLESHEETS_VALUES_UPDATE" else real(tool, args))
    with pytest.raises(address.AddressChangeFailed):
        address.run(env_for("new address 7313 Juniper Ave, Denver, CO 80205"), gw)
    assert store.db.execute("SELECT COUNT(*) FROM tool_calls WHERE tool='GITHUB_CREATE_AN_ISSUE'").fetchone()[0] == 0


def test_address_ticket_failure_tells_the_employee(setup):
    s, store, ro, gw = setup
    real = gw._simulate
    gw._simulate = lambda tool, args: (ToolResult(False, None, "dry", error="repo not found")
                                       if tool == "GITHUB_CREATE_AN_ISSUE" else real(tool, args))
    reply, result, extra = address.run(env_for("new address 7313 Juniper Ave, Denver, CO 80205"), gw)
    assert result == "address updated; People ticket failed"
    assert "not done yet" in reply.text and extra["ticket_error"] == "repo not found"
