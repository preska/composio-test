"""Classification end to end: the onboarding workflow, the mock balance, and where the result is shown."""

import pytest
from support import A, ScriptedModel, final, rows, run, say, tool_call, value

from helpdesk import mocks, panel
from helpdesk.gateway import ISSUE, ToolResult
from helpdesk.pipeline import Helpdesk

ONBOARDING = "We have a new employee joining next week."


def test_onboarding_gives_each_team_one_task_and_grants_nothing(env):
    _, store, _, gw = env
    r = run(gw, ScriptedModel(classify=("onboarding", False)), ONBOARDING)
    assert r.route == "workflow:onboarding" and r.routing.targets == ("HR", "IT")
    assert rows(store, "SELECT kind, payload->'calls' FROM approvals") == [("onboarding", [])]
    assert rows(store, "SELECT acting_user, tool FROM tool_calls") == [("ticket_bot", ISSUE)]


def test_onboarding_says_so_when_the_ticket_fails(env):
    _, store, _, gw = env
    gw._log_only_result = lambda tool, args: ToolResult(False, None, "dry", error="repo not found")
    r = run(gw, ScriptedModel(classify=("onboarding", False)), ONBOARDING)
    assert "couldn't open the IT ticket" in r.reply.text
    assert value(store, "SELECT count(*) FROM approvals WHERE kind = 'onboarding'") == 1


def test_pto_balance_is_always_the_requesters_and_goes_by_dm(env):
    _, _, _, gw = env
    days = mocks.pto_days_left(A)
    llm = ScriptedModel(
        tool_call("get_pto_balance", employee_id="E1030"),  # the argument is ignored
        say("Done."),
        final("answered", f"You have {days} PTO days left."),
        classify=("record_question", False),
    )
    r = run(gw, llm, "How many vacation days do I have left?")
    assert r.reply.visibility == "dm" and str(days) in r.reply.text


def test_an_agent_cannot_use_another_agents_tool(env):
    _, _, _, gw = env
    llm = ScriptedModel(
        tool_call("open_it_ticket", category="accessory"), say("No."), final("answered", "I can't do that."),
        classify=("policy_question", False),
    )
    r = run(gw, llm, "What is our PTO policy?")
    assert r.detail["refused"] == ["open_it_ticket"]


@pytest.fixture
def helpdesk(env):
    s, store, _, _ = env
    hd = Helpdesk(s, store, use_cache=False)

    def use(model):
        hd.llm = hd.gw.llm = model
        return hd

    return use


def test_the_panel_shows_the_whole_decision(helpdesk):
    from support import env_for

    model = ScriptedModel(
        say("Try restarting."), final("answered", "Try restarting the VPN client."),
        classify=("laptop_issue", False),
        taxonomy={"domain": "IT", "intent": "troubleshooting", "execution_type": "workflow", "confidence": 0.92},
    )
    env = env_for("My computer is acting weird")
    text = panel.render(env, helpdesk(model).handle(env))
    for shown in ("My computer is acting weird", "LLM: no rule matched", "IT", "troubleshooting", "workflow", "IT Agent", "92%", "Try restarting the VPN client."):
        assert shown in text


def test_the_panel_names_the_rule_that_decided(helpdesk):
    from support import env_for

    env = env_for("My VPN is not connecting")
    model = ScriptedModel(say("Restart it."), final("answered", "Try restarting the VPN client."))
    text = panel.render(env, helpdesk(model).handle(env))
    assert "Rules: clear match" in text and "network" in text and "95% (set in the rule)" in text


def test_the_panel_also_covers_an_unverified_sender(helpdesk):
    from support import env_for

    env = env_for("What is our PTO policy?")
    env.slack_handle = "@someone.else"
    o = helpdesk(ScriptedModel()).handle(env)
    assert o.route == "human_review" and "Human review" in panel.render(env, o)
