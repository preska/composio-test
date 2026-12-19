"""The Slack adapter end to end, with a fake Bolt app and client (no network):
a sensitive request posts an approval card; a click by anyone but the named
approver is refused; the approver's click resumes the paused loop and DMs the requester."""

import pytest
from support import HR, ScriptedModel, final, say

import helpdesk.adapters.slack as slack
from helpdesk.config import load_settings
from helpdesk.pipeline import Helpdesk

REQUESTER, REQUESTER_SLACK = "E1026", "U_REQ"
HR_SLACK, OTHER_SLACK = "U_HR", "U_OTHER"


class FakeApp:
    def __init__(self, token):
        self.handlers = {}

    def event(self, name):
        return lambda fn: self.handlers.setdefault(f"event:{name}", fn)

    def action(self, name):
        return lambda fn: self.handlers.setdefault(f"action:{name}", fn)


class FakeClient:
    def __init__(self):
        self.calls = []

    def __getattr__(self, method):
        def call(**kw):
            self.calls.append((method, kw))
            return {"channel": {"id": "D_" + kw.get("users", "")}, "ts": "2.0"}

        return call

    def sent(self, method):
        return [kw for m, kw in self.calls if m == method]


@pytest.fixture
def bot(tmp_path, monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK_HELPDESK_CHANNEL", "C_HELP")
    monkeypatch.setenv("SLACK_APPROVALS_CHANNEL", "C_APPR")
    monkeypatch.setenv("SLACK_USER_MAP", f"{REQUESTER_SLACK}:{REQUESTER},{HR_SLACK}:{HR},{OTHER_SLACK}:E1010")
    s = load_settings(
        dry_run=True,
        db_path=tmp_path / "h.db",
        master_sheet="master",
        tickets_repo="acme/helpdesk",
        hr_approver=HR,
    )
    monkeypatch.setattr(slack, "load_settings", lambda: s)
    model = ScriptedModel()  # a sensitive request reaches no model before the decision
    built = {}

    def helpdesk(settings, store):
        hd = Helpdesk(settings, store, use_cache=False)
        hd.llm = hd.gw.llm = model
        built["hd"] = hd
        return hd

    monkeypatch.setattr(slack, "Helpdesk", helpdesk)
    monkeypatch.setattr("slack_bolt.App", FakeApp)
    app = slack.build_app()
    return app, built["hd"], model


def _click(app, client, who, action, card):
    body = {
        "user": {"id": who},
        "actions": [{"value": card["blocks"][1]["elements"][0]["value"]}],
        "channel": {"id": "C_APPR"},
        "message": {"ts": "9.0", "text": card["text"], "blocks": card["blocks"]},
    }
    app.handlers[f"action:{action}"](lambda: None, body, client)


def test_click_by_approver_resumes_the_loop_and_dms_the_requester(bot):
    app, hd, model = bot
    client = FakeClient()
    app.handlers["event:message"](
        {
            "channel": "C_HELP",
            "user": REQUESTER_SLACK,
            "ts": "1700000000.0001",
            "text": "Please update Marcus Kim's title to Staff Engineer",
        },
        client,
    )
    cards = [m for m in client.sent("chat_postMessage") if m["channel"] == "C_APPR"]
    assert len(cards) == 1
    aid = cards[0]["blocks"][1]["elements"][0]["value"]
    assert hd.store.get_run(aid)["status"] == "paused"

    other = FakeClient()
    _click(app, other, OTHER_SLACK, "approve", cards[0])
    assert other.sent("chat_postEphemeral") and hd.store.get_approval(aid)["status"] == "pending"
    assert hd.store.get_run(aid)["status"] == "paused"  # a refused click resumes nothing

    model.messages = [say("Approved."), final("answered", "Your title change was approved and made.")]
    approver = FakeClient()
    _click(app, approver, HR_SLACK, "approve", cards[0])
    assert hd.store.get_approval(aid)["status"] == "executed"
    assert hd.store.get_run(aid)["status"] == "resumed"
    dms = approver.sent("chat_postMessage")
    assert dms and dms[-1]["channel"] == f"D_{REQUESTER_SLACK}" and "approved" in dms[-1]["text"]
