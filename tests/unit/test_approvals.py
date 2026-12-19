"""Approval items: who approves, what runs, and what never runs."""

import pytest
from support import HR, IT, mk

from helpdesk import approvals
from helpdesk.gateway import READ, WRITE, GatewayDenied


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
    calls = store.db.execute(
        "SELECT acting_user, tool, status FROM tool_calls WHERE approval_id=? ORDER BY id", (aid,)
    ).fetchall()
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
        store.db.execute(
            "SELECT COUNT(*) FROM tool_calls WHERE tool=? AND approval_id=?", (WRITE, aid)
        ).fetchone()[0]
        == 0
    )


def test_rejection_runs_nothing(env):
    s, store, ro, gw = env
    e = mk("Can you move Zara Patel under Carlos Reyes effective Monday?", emp=HR)
    aid, _, _ = approvals.intake(e, "manager_change", gw, store)
    assert approvals.decide(aid, HR, False, gw, store, reason="not yet")["status"] == "rejected"
    assert store.db.execute("SELECT COUNT(*) FROM tool_calls WHERE approval_id=?", (aid,)).fetchone()[0] == 0


def test_approved_call_cannot_be_swapped(env):
    s, store, ro, gw = env
    e = mk("Please update Marcus Kim's title to Staff Engineer, promo approved", emp="E1026")
    aid, _, prop = approvals.intake(e, "title_change", gw, store)
    store.update_approval(aid, status="approved", decided_by=HR)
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
