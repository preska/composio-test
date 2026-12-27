"""The Slack adapter end to end, with a fake Bolt app and client (no network):
a sensitive request posts an approval card; a click by anyone but the named
approver is refused; the approver's click resumes the paused loop and DMs the requester."""

import pytest
from support import HR, ScriptedModel, final, say, tool_call, value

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
def bot(db_url, monkeypatch):
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-test")
    monkeypatch.setenv("SLACK_HELPDESK_CHANNEL", "C_HELP")
    monkeypatch.setenv("SLACK_APPROVALS_CHANNEL", "C_APPR")
    monkeypatch.setenv("SLACK_USER_MAP", f"{REQUESTER_SLACK}:{REQUESTER},{HR_SLACK}:{HR},{OTHER_SLACK}:E1010")
    s = load_settings(
        dry_run=True,
        database_url=db_url,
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
    working, done = approver.sent("chat_update")
    assert "working on it" in working["text"] and "executed" in done["text"]
    assert not [b for m in (working, done) for b in m["blocks"] if b["type"] == "actions"]
    assert not [m for m in other.sent("chat_update") if "working on it" in m["text"]]
    dms = approver.sent("chat_postMessage")
    assert dms and dms[-1]["channel"] == f"D_{REQUESTER_SLACK}" and "approved" in dms[-1]["text"]


def test_the_buttons_come_back_if_the_decision_fails(bot, monkeypatch):
    app, hd, _ = bot
    client = FakeClient()
    text = "Please update Marcus Kim's title to Staff Engineer"
    app.handlers["event:message"](
        {"channel": "C_HELP", "user": REQUESTER_SLACK, "ts": "1700000000.0021", "text": text}, client
    )
    card = next(m for m in client.sent("chat_postMessage") if m["channel"] == "C_APPR")

    def fail(*a, **kw):
        raise RuntimeError("database down")

    monkeypatch.setattr(slack.approvals, "decide", fail)
    approver = FakeClient()
    with pytest.raises(RuntimeError):
        _click(app, approver, HR_SLACK, "approve", card)
    assert approver.sent("chat_update")[-1]["blocks"] == card["blocks"]


ADDRESS_MESSAGE = {
    "channel": "C_HELP",
    "user": REQUESTER_SLACK,
    "ts": "1700000000.0002",
    "text": "I moved. My new home address is 7 Test Street, Austin TX 78701.",
}


def test_a_message_delivered_twice_is_handled_once(bot):
    app, hd, model = bot
    model.classify = ("address_change", False)
    first, second = FakeClient(), FakeClient()
    app.handlers["event:message"](dict(ADDRESS_MESSAGE), first)
    app.handlers["event:message"](dict(ADDRESS_MESSAGE), second)
    assert first.calls and not second.calls
    writes = "SELECT count(*) FROM audit.tool_calls WHERE tool = 'GOOGLESHEETS_VALUES_UPDATE'"
    assert value(hd.store, writes) == 1
    assert value(hd.store, "SELECT count(*) FROM audit.events WHERE event = 'duplicate_dropped'") == 1
    assert value(hd.store, "SELECT status FROM helpdesk.deliveries") == "done"


def test_a_failed_message_is_not_run_again(bot, monkeypatch):
    app, hd, _ = bot
    runs = []

    def fail(env):
        runs.append(env.request_id)
        raise RuntimeError("failed part-way")

    monkeypatch.setattr(hd, "handle", fail)
    with pytest.raises(RuntimeError):
        app.handlers["event:message"](dict(ADDRESS_MESSAGE), FakeClient())
    app.handlers["event:message"](dict(ADDRESS_MESSAGE), FakeClient())
    assert len(runs) == 1
    assert value(hd.store, "SELECT status FROM helpdesk.deliveries") == "failed"


@pytest.mark.parametrize(
    "text,classify,channel",
    [
        ("We have a new employee joining next week.", ("onboarding", False), "C_HELP"),
        ("Please update my title to Staff Engineer", ("title_change", True), "C_APPR"),
    ],
)
def test_classification_is_shown_and_sensitive_ones_only_to_approvers(bot, monkeypatch, text, classify, channel):
    _, hd, model = bot
    model.classify = classify
    shown = load_settings(**{**hd.s.__dict__, "show_classification": True})
    monkeypatch.setattr(slack, "load_settings", lambda: shown)
    app, client = slack.build_app(), FakeClient()
    app.handlers["event:message"]({**ADDRESS_MESSAGE, "text": text}, client)
    cards = [m for m in client.sent("chat_postMessage") if "was classified" in m["text"]]
    assert [m["channel"] for m in cards] == [channel]


def test_classification_is_hidden_by_default(bot):
    app, _, model = bot
    model.classify = ("onboarding", False)
    client = FakeClient()
    app.handlers["event:message"]({**ADDRESS_MESSAGE, "text": "We have a new employee joining next week."}, client)
    assert not [m for m in client.sent("chat_postMessage") if "was classified" in m["text"]]


def test_the_answer_to_a_clarifying_question_is_handled_with_the_first_message(bot):
    app, hd, model = bot
    model.taxonomy = {"domain": "General", "intent": "general_question", "execution_type": "general_response", "confidence": 0.3}
    first = {"channel": "C_HELP", "user": REQUESTER_SLACK, "ts": "1700000000.0005", "text": "Can you help me?"}
    client = FakeClient()
    app.handlers["event:message"](dict(first), client)
    assert "reply here" in client.sent("chat_postMessage")[0]["text"]

    reply = {**first, "thread_ts": first["ts"], "ts": "1700000000.0006", "text": "I can't open my email"}
    stranger = FakeClient()
    app.handlers["event:message"]({**reply, "user": OTHER_SLACK, "ts": "1700000000.00055"}, stranger)
    assert not stranger.calls  # only the person who asked can answer

    model.classify, model.taxonomy = ("laptop_issue", False), {**model.taxonomy, "domain": "IT", "confidence": 0.9}
    model.messages = [say("Try again."), final("answered", "Try restarting your mail app.")]
    answer = FakeClient()
    app.handlers["event:message"](dict(reply), answer)
    sent = answer.sent("chat_postMessage")
    assert sent[0]["thread_ts"] == first["ts"] and "mail app" in sent[0]["text"]
    assert hd.store.get_request("slack_1700000000_0006").text == "Can you help me?\nI can't open my email"

    thanks = FakeClient()
    app.handlers["event:message"]({**reply, "ts": "1700000000.0007", "text": "OK, thanks!"}, thanks)
    assert not thanks.calls

    # still broken: the agent sees the conversation and opens the ticket it offered
    model.messages = [
        tool_call("open_it_ticket", category="it_problem"),
        say("Done."),
        final("ticket_opened", "I've opened a ticket."),
    ]
    app.handlers["event:message"]({**reply, "ts": "1700000000.0008", "text": "Still broken"}, FakeClient())
    r = hd.store.get_request("slack_1700000000_0008")
    assert r.text == "Can you help me?\nI can't open my email\nStill broken"
    assert [c["tool"] for c in hd.store.trail(r.request_id)["tool_calls"]] == ["GITHUB_CREATE_AN_ISSUE"]

    # once a ticket is open, replies don't start the agent again
    after = FakeClient()
    app.handlers["event:message"]({**reply, "ts": "1700000000.0009", "text": "Any news?"}, after)
    assert not after.calls


def test_a_sensitive_reply_in_a_thread_goes_to_a_person(bot):
    app, hd, model = bot
    model.classify, model.messages = ("policy_question", False), [say("20."), final("answered", "You get 20 days a year.")]
    first = {"channel": "C_HELP", "user": REQUESTER_SLACK, "ts": "1700000000.0011", "text": "What's our PTO policy?"}
    app.handlers["event:message"](dict(first), FakeClient())
    client = FakeClient()
    reply = {**first, "thread_ts": first["ts"], "ts": "1700000000.0012", "text": "Also change my title to Director"}
    app.handlers["event:message"](reply, client)
    assert any(m["channel"] == "C_APPR" for m in client.sent("chat_postMessage"))
