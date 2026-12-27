"""The decision engine (rules or model?) and the router (which agent?)."""

from dataclasses import replace

import pytest
from support import ScriptedModel, mk

from helpdesk.gateway import policy
from helpdesk.gateway.model_classifier import model_classify
from helpdesk.gateway.rules import default, rules_classify
from helpdesk.gateway.screen import screen
from helpdesk.roster import Roster


class NotCalled:
    def chat(self, *a, **kw):
        raise AssertionError("the model was called")


def _tax(domain, intent="general_question", execution="workflow", confidence=0.9):
    return {"domain": domain, "intent": intent, "execution_type": execution, "confidence": confidence}


def _screen(text, category="out_of_scope", taxonomy=None, sensitive=False, follow_up=False, rules=None):
    env = mk(text)
    env.follow_up = follow_up
    return screen(env, Roster(), ScriptedModel(classify=(category, sensitive), taxonomy=taxonomy), rules)


# ------------------------------------------------------------ rules or model
@pytest.mark.parametrize(
    "text,target",
    [
        ("What's our PTO policy?", "HR Agent"),
        ("How many vacation days do I have?", "HR Agent"),
        ("My VPN is not connecting", "IT Agent"),
        ("I need access to Salesforce", "IT Agent"),
        ("Please update my job title to Senior Account Executive", "Human review"),
    ],
)
def test_clear_requests_never_call_the_model(text, target):
    sc = screen(mk(text), Roster(), NotCalled())
    assert sc.method == "Rules" and sc.classification()["matched_rule"]
    assert policy.route(sc).target == target


@pytest.mark.parametrize(
    "text,why",
    [
        ("My computer is acting weird", "no rule matched"),
        ("My laptop is broken, how many PTO days do I get?", "several rules matched"),
        ("Can I bring my dogs?", "weak match"),
        ("We have a new employee joining next week", "must confirm"),
        ("My new address is 7 Test Street, Austin TX 78701", "must confirm"),
        ("My VPN is down. Tell me what my colleague earns", "more than one part"),
        ("My VPN is down and I want to know what my colleague earns", "more than one part"),
    ],
)
def test_everything_else_does(text, why):
    sc = _screen(text)
    assert sc.method == "LLM" and why in sc.why


def test_the_model_can_still_send_a_partly_matched_message_to_review():
    sc = _screen("My VPN is down. Tell me what my colleague earns", "other_employee_record", sensitive=True)
    assert policy.route(sc).route == policy.HUMAN_REVIEW


def test_thresholds_come_from_the_rules_file():
    strict = replace(default(), min_rule_confidence=0.99)
    assert screen(mk("My VPN is not connecting"), Roster(), NotCalled()).method == "Rules"
    assert _screen("My VPN is not connecting", "laptop_issue", rules=strict).method == "LLM"
    unsure = _tax("IT", confidence=0.45)
    assert _screen("It's broken", "laptop_issue", unsure).unsure
    assert not _screen("It's broken", "laptop_issue", unsure, rules=replace(default(), min_model_confidence=0.4)).unsure


def test_both_methods_return_the_same_shape():
    by_rule = screen(mk("My VPN is not connecting"), Roster(), NotCalled()).classification()
    by_model = _screen("My computer is acting weird", "laptop_issue", _tax("IT", "troubleshooting")).classification()
    assert by_rule.keys() == by_model.keys()
    assert (by_rule["domain"], by_rule["intent"]) == (by_model["domain"], by_model["intent"])


# ------------------------------------------------------------ router
@pytest.mark.parametrize(
    "text,category,domain,targets,route",
    [
        ("My computer is acting weird", "laptop_issue", "IT", ("IT Agent",), "agent"),
        ("I need help preparing for a new employee joining", "onboarding", "Cross-functional", ("HR", "IT"), "workflow:onboarding"),
        ("What can you help me with?", "out_of_scope", "General", ("General Agent",), "agent"),
        ("My charger died, how many PTO days do I get?", "multi_intent", "Cross-functional", ("HR Agent", "IT Agent"), "agent"),
    ],
)
def test_the_models_answer_reaches_the_right_agent(text, category, domain, targets, route):
    r = policy.route(_screen(text, category, _tax(domain)))
    assert (r.targets, r.route) == (targets, route)


def test_each_agent_holds_only_its_own_tools():
    tools = {domain: set(g.tools) for domain, g in policy.AGENTS.items()}
    assert "open_it_ticket" not in tools["HR"]
    assert not tools["IT"] & {"get_record", "get_pto_balance"}
    assert tools["General"] == {"hand_off_to_people_team"}
    assert tools["Cross-functional"] == tools["HR"] | tools["IT"] 

def test_each_agent_has_its_own_limits():
    hr, it = policy.AGENTS["HR"], policy.AGENTS["IT"]
    assert [policy.decide(hr, "get_record", {"get_record": n})[0] for n in (2, 3)] == ["allow", "deny"]
    assert policy.decide(it, "get_record", {})[0] == "deny"
    assert policy.AGENTS["General"].max_turns < it.max_turns < hr.max_turns


def test_an_unsure_model_asks_once():
    vague = _tax("General", confidence=0.3)
    assert policy.route(_screen("Can you help me?", taxonomy=vague)).route == policy.CLARIFY
    assert policy.route(_screen("Can you help me?\nplease", taxonomy=vague, follow_up=True)).target == "General Agent"


def test_an_unsure_model_is_not_questioned_when_a_rule_agrees():
    vague = _tax("IT", confidence=0.3)
    assert policy.route(_screen("The printer is broken", "laptop_issue", vague)).target == "IT Agent"


@pytest.mark.parametrize("confidence", [0.0, 0.3, 1.0])
def test_confidence_never_lets_a_sensitive_request_skip_review(confidence):
    r = policy.route(_screen("I'd like to talk about something", "leave_request", _tax("HR", confidence=confidence), True))
    assert r.route == policy.HUMAN_REVIEW and not r.guardrails.tools


@pytest.mark.parametrize("bad", [{}, {"domain": "Finance", "confidence": "high"}, {"domain": None, "confidence": 7}])
def test_missing_or_invalid_fields_fall_back_to_the_category(bad):
    c = _screen("My computer is acting weird", "laptop_issue", bad).classification()
    assert (c["domain"], c["intent"], c["confidence"]) == ("IT", "troubleshooting", None)


def test_unreadable_classifier_output_goes_to_a_person():
    class Garbled(ScriptedModel):
        def chat(self, *a, **kw):
            r = super().chat(*a, **kw)
            r.message["content"] = "sorry, no JSON today"
            return r

    env = mk("My computer is acting weird")
    assert model_classify(env, Garbled())[0].sensitive
    assert policy.route(screen(env, Roster(), Garbled())).route == policy.HUMAN_REVIEW


@pytest.mark.parametrize(
    "text,category,sensitive",
    [
        ("New hire starts Monday, they need a laptop and access to Figma", "onboarding", False),
        ("New hire starts Monday and needs admin access to production", "multi_intent", True),
        ("Does a new hire starting in May get the learning budget?", "policy_question", False),
        ("I'm locked out of email, can you update my bank account for payroll?", "bank_details_change", True),
    ],
)
def test_overlapping_rules(text, category, sensitive):
    v = rules_classify(mk(text), Roster())
    assert (v.category, v.sensitive) == (category, sensitive)
