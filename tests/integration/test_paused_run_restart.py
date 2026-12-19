"""A paused agent loop survives a restart: the approval and the saved conversation
are in SQLite, so a new process can decide and resume it."""

from support import HR, ScriptedModel, final, run, say

from helpdesk import approvals
from helpdesk.agent import Agent
from helpdesk.config import load_settings
from helpdesk.gateway import Gateway
from helpdesk.roster import Roster
from helpdesk.store import Store


def _gateway(db):
    s = load_settings(dry_run=True, master_sheet="master", tickets_repo="acme/helpdesk", hr_approver=HR)
    store = Store(db)
    return store, Gateway(s, store, Roster())


def test_paused_loop_resumes_after_restart(tmp_path):
    db = tmp_path / "helpdesk.db"
    store, gw = _gateway(db)
    r = run(
        gw,
        ScriptedModel(),
        "Please update Marcus Kim's title to Staff Engineer, promo approved",
        emp="E1026",
    )
    aid = r.approval_id
    assert store.get_run(aid)["status"] == "paused"
    store.db.close()  # the process stops

    store, gw = _gateway(db)  # a new process, same database
    assert approvals.decide(aid, HR, True, gw, store)["status"] == "executed"
    gw.llm = ScriptedModel(say("Approved."), final("answered", "Your title change was approved and made."))
    session, msgs, decision = gw.resume(aid)
    out = Agent().resume(session, msgs, decision)
    assert out.reply.visibility == "dm" and "approved" in out.reply.text
    assert store.get_run(aid)["status"] == "resumed"
