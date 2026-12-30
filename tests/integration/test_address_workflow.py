"""The fixed address workflow, run as the employee, and its failure handling."""

from support import A, ScriptedModel, env_for, mk, rows, run, value

from helpdesk.gateway import ISSUE, READ, WRITE, ToolResult
from helpdesk.roster import Roster
from helpdesk.workflows import address


def test_address_workflow_acts_as_employee(env):
    s, store, ro, gw = env
    e = mk("I'm moving on the 15th, can my address be changed to 1141 Aspen Dr, Denver, CO 80205 from then?")
    reply, result, extra = address.run(e, gw)
    calls = rows(store, "SELECT acting_user, tool FROM tool_calls ORDER BY id")
    assert [tuple(c) for c in calls] == [(A, READ), (A, WRITE), ("ticket_bot", ISSUE)]
    assert reply.visibility == "dm" and extra["effective_date"] == "2026-12-15"
    body = value(store, "SELECT args::text FROM tool_calls WHERE tool=%s", (ISSUE,))
    assert "1141 Aspen" not in body  # no address in the public ticket


def test_address_write_failure_goes_to_review(setup):
    s, store, ro, gw = setup
    real = gw._log_only_result
    gw._log_only_result = lambda tool, args: (
        ToolResult(False, None, "dry", error="quota exceeded")
        if tool == "GOOGLESHEETS_VALUES_UPDATE"
        else real(tool, args)
    )
    r = run(
        gw,
        ScriptedModel(classify=("address_change", False)),
        "new address 7313 Juniper Ave, Denver, CO 80205",
    )
    assert r.route == "workflow:address_change" and r.result.startswith("workflow failed, sent for review")
    assert r.approval_id
    assert (
        value(store, "SELECT COUNT(*) FROM tool_calls WHERE tool='GITHUB_CREATE_AN_ISSUE'")
        == 0
    )


def test_address_ticket_failure_tells_the_employee(setup):
    s, store, ro, gw = setup
    real = gw._log_only_result
    gw._log_only_result = lambda tool, args: (
        ToolResult(False, None, "dry", error="repo not found")
        if tool == "GITHUB_CREATE_AN_ISSUE"
        else real(tool, args)
    )
    env = env_for("new address 7313 Juniper Ave, Denver, CO 80205")
    Roster().enrich(env)
    reply, result, extra = address.run(env, gw)
    assert result == "address updated; People ticket failed"
    assert "not done yet" in reply.text and extra["ticket_error"] == "repo not found"


def test_one_digit_house_number_is_written(env):
    # Regression: house numbers needed 2-6 digits, so "7 Test Street" was never accepted.
    _, store, _, gw = env
    real, written = gw._log_only_result, []

    def spy(tool, args):
        if tool == WRITE:
            written.append(args["values"])
        return real(tool, args)

    gw._log_only_result = spy
    _, result, _ = address.run(mk("I moved. My new home address is 7 Test Street, Austin TX 78701."), gw)
    assert result == "address updated"
    assert written == [[["7 Test Street, Austin, TX 78701"]]]
    # The sheet gets the address; the audit log records the change without it.
    audit = str(rows(store, "SELECT args::text FROM audit.tool_calls UNION ALL SELECT detail::text FROM audit.events"))
    assert "Test Street" not in audit and "[street address]" in audit


def test_po_box_is_not_a_home_address(env):
    _, store, _, gw = env
    reply, result, _ = address.run(mk("new address is PO Box 123, Austin, TX 78701"), gw)
    assert "PO box" in reply.text and result.startswith("asked for a street address")
    assert value(store, "SELECT COUNT(*) FROM tool_calls") == 0
