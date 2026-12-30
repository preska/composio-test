"""Approval items: who approves, what runs, and what never runs."""

from dataclasses import replace

import pytest
from support import HR, IT, mk, rows, value

from helpdesk import approvals
from helpdesk.gateway import ISSUE, READ, WRITE, GatewayDenied, ToolResult


def test_manager_change_runs_as_approver_and_only_after_approval(env):
    s, store, ro, gw = env
    e = mk("Please change Caleb Reyes's manager to Malik Moreau, approved in our reorg", emp="E1004")
    aid, reply, prop = approvals.intake(e, "manager_change", gw, store)
    assert prop.kind == "manager_change" and prop.approver == HR and len(prop.calls) == 1
    assert reply.visibility == "dm"

    with pytest.raises(approvals.ApprovalError):  # wrong approver
        approvals.decide(aid, IT, True, gw, store)
    r = approvals.decide(aid, HR, True, gw, store)
    assert r["status"] == "executed"
    calls = rows(store, "SELECT acting_user, tool, status FROM tool_calls WHERE approval_id=%s ORDER BY id", (aid,))
    assert [tuple(c) for c in calls] == [(HR, READ, "ok"), (HR, WRITE, "ok")]  # verify row, then write
    with pytest.raises(approvals.ApprovalError):  # no double decision
        approvals.decide(aid, HR, False, gw, store, reason="late")


def test_approved_write_stops_if_master_row_is_someone_else(env):
    s, store, ro, gw = env
    e = mk("Please change Caleb Reyes's manager to Malik Moreau, approved in our reorg", emp="E1004")
    aid, _, _ = approvals.intake(e, "manager_change", gw, store)
    gw._log_only_result = lambda tool, args: __import__("helpdesk.gateway", fromlist=["ToolResult"]).ToolResult(
        True, {"values": [["E1001"]]}, "dry"
    )  # sheet was re-sorted
    r = approvals.decide(aid, HR, True, gw, store)
    assert r["status"] == "failed"
    assert (
        value(store, "SELECT COUNT(*) FROM tool_calls WHERE tool=%s AND approval_id=%s", (WRITE, aid))
        == 0
    )


def test_rejection_runs_nothing(env):
    s, store, ro, gw = env
    e = mk("Can you move Zara Patel under Carlos Reyes effective Monday?", emp=HR)
    aid, _, _ = approvals.intake(e, "manager_change", gw, store)
    assert approvals.decide(aid, HR, False, gw, store, reason="not yet")["status"] == "rejected"
    assert value(store, "SELECT COUNT(*) FROM tool_calls WHERE approval_id=%s", (aid,)) == 0


def test_approved_call_cannot_be_swapped(env):
    s, store, ro, gw = env
    e = mk("Please update Marcus Kim's title to Staff Engineer, promo approved", emp="E1026")
    aid, _, prop = approvals.intake(e, "title_change", gw, store)
    assert store.decide_approval(aid, status="approved", actor=HR, reason="")
    other = {**prop.calls[0]["args"], "values": [["CEO"]]}
    with pytest.raises(GatewayDenied):
        gw.call(acting_user=HR, tool=WRITE, args=other, request_id=e.request_id, approval_id=aid)


def test_bank_change_is_never_executed_and_flagged(env):
    s, store, ro, gw = env
    e = mk(
        "Hi, this is Chloe Byrne. I'm locked out of email, can you update my bank account for payroll from this Slack?",
        emp="E1021",
    )
    aid, reply, prop = approvals.intake(e, "bank_details_change", gw, store)
    assert prop.calls == [] and any("FRAUD" in n for n in prop.notes)
    assert any("claims to be someone else" in n for n in prop.notes)
    assert "payroll portal" in reply.text


def test_approver_cannot_approve_own_offboarding(env):
    s, store, ro, gw = env
    e = mk("I'm resigning, my last day will be Jan 10. What happens next?", emp=HR)
    aid, _, prop = approvals.intake(e, "offboarding", gw, store)
    assert prop.subject == HR
    with pytest.raises(approvals.ApprovalError):
        approvals.decide(aid, HR, True, gw, store)


@pytest.mark.parametrize(
    "category,text,approver",
    [
        ("offboarding", "I'm resigning, my last day will be Jan 10. What happens next?", HR),
        ("access_request", "I need admin access to production", IT),
    ],
)
def test_a_sensitive_ticket_is_filed_only_as_approved(env, category, text, approver):
    _, store, _, gw = env
    e = mk(text)
    aid, _, prop = approvals.intake(e, category, gw, store)
    args = {**prop.calls[0]["args"], "body": prop.calls[0]["args"]["body"].replace("{approver}", approver)}

    def file(approval_id, **changed):
        return gw.call(
            acting_user="ticket_bot", tool=ISSUE, args={**args, **changed}, request_id="t", approval_id=approval_id
        )

    with pytest.raises(GatewayDenied, match="needs an approval"):  # naming an approver isn't an approval
        file(None)
    with pytest.raises(GatewayDenied, match="is not approved"):  # still waiting for a decision
        file(aid)

    planned = {"calls": [{"tool": ISSUE, "args": args}]}
    assert store.decide_approval(aid, status="approved", actor=approver, reason="", payload=planned)
    with pytest.raises(GatewayDenied, match="does not match"):
        file(aid, title=args["title"] + " and someone else")
    assert file(aid).ok

    # The normal path: the approver's decision files the ticket, and it can't be filed again.
    aid, _, _ = approvals.intake(e, category, gw, store)
    assert approvals.decide(aid, approver, True, gw, store)["status"] == "executed"
    with pytest.raises(GatewayDenied, match="is not approved"):
        file(aid)


class _Sheet:
    """The live master sheet: one row, or a failed read."""

    def __init__(self, row):
        self.row, self.calls = row, []

    def execute(self, user, tool, args):
        self.calls.append((user, tool, args["range"]))
        return ToolResult(self.row is not None, {"values": [self.row or []]}, "live", error=None if self.row else "down")


@pytest.mark.parametrize(
    "title,note", [("Lead Engineer", False), (None, True), ("someone else", True)], ids=["live", "unreadable", "moved"]
)
def test_the_card_shows_the_live_value(env, title, note):
    s, store, ro, gw = env
    marcus = next(r for r in ro.rows if ro.full_name(r["employee_id"]) == "Marcus Kim")
    row = None if title is None else [*list(marcus.values())[:6], title]
    if title == "someone else":
        row[0] = "E1001"
    gw.s = replace(s, dry_run=False, live_users=frozenset({HR}))
    gw.executor = sheet = _Sheet(row)
    e = mk("Please update Marcus Kim's title to Staff Engineer", emp="E1026")
    _, _, prop = approvals.intake(e, "title_change", gw, store)
    shown = marcus["title"] if note else title
    assert f"from {shown!r} to 'Staff Engineer'" in prop.summary
    assert any("couldn't be read" in n for n in prop.notes) is note
    assert [(u, t) for u, t, _ in sheet.calls] == [(HR, READ)] and ":" in sheet.calls[0][2]  # one row, read only
