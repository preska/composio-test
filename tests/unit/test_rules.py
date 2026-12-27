"""The rules file: what each rule matches, and what a bad file is refused for."""

import pytest
from support import mk

from helpdesk.config import ConfigError
from helpdesk.gateway import rules
from helpdesk.gateway.rules import RULES_FILE, rules_classify
from helpdesk.roster import Roster


def _classify(text, ruleset=None):
    return rules_classify(mk(text), Roster(), ruleset)


@pytest.mark.parametrize(
    "text,rule,domain,intent",
    [
        ("What's our PTO policy?", "pto_policy", "HR", "hr_information"),
        ("How many vacation days do I have?", "pto_balance", "HR", "employee_information"),
        ("When is open enrollment?", "benefits", "HR", "hr_information"),
        ("When is the next payday?", "payroll_dates", "HR", "hr_information"),
        ("My VPN is not connecting", "network", "IT", "troubleshooting"),
        ("I forgot my password", "password", "IT", "it_support"),
        ("I need access to Salesforce", "application_access", "IT", "application_access"),
        ("We have a new employee joining next week", "onboarding", "Cross-functional", "onboarding"),
    ],
)
def test_a_known_request_matches_its_rule(text, rule, domain, intent):
    v = _classify(text)
    assert (v.rule, v.domain, v.intent) == (rule, domain, intent) and not v.sensitive


def test_the_highest_priority_rule_of_a_category_wins():
    v = _classify("How many vacation days do I have?")
    assert {"pto_balance", "pto_policy", "policy_other"} <= set(v.matched) and v.rule == "pto_balance"
    assert not v.conflict  # one topic, so not a conflict


def test_rules_for_different_topics_are_a_conflict():
    v = _classify("My laptop is broken, how many PTO days do I get?")
    assert v.conflict and {"equipment", "pto_policy"} <= set(v.matched)


NEW_RULE = """
[[rule]]
id = "badge"
category = "laptop_issue"
domain = "IT"
intent = "it_support"
execution_type = "workflow"
confidence = 0.9
priority = 20
keywords = ["building badge"]
"""


def test_a_rule_can_be_added_in_the_file_alone(tmp_path):
    f = tmp_path / "rules.toml"
    f.write_text(RULES_FILE.read_text() + NEW_RULE)
    assert _classify("I lost my building badge").rule is None
    assert _classify("I lost my building badge", rules.load(f)).rule == "badge"


@pytest.mark.parametrize(
    "old,new,problem",
    [
        ('category = "laptop_issue"', 'category = "badges"', "unknown category"),
        ('domain = "IT"', 'domain = "Facilities"', "unknown domain"),
        ("confidence = 0.9", "confidence = 9", "between 0 and 1"),
        ('keywords = ["building badge"]', "", "keywords or patterns"),
        ('keywords = ["building badge"]', "patterns = ['(']", "bad pattern"),
        ('id = "badge"', 'id = "network"', "share an id"),
        # the file can't switch protections off
        ('category = "laptop_issue"', 'category = "pay_change"', "must be sensitive"),
        ('category = "laptop_issue"', 'category = "address_change"', "confirm = true"),
    ],
)
def test_a_bad_rule_is_refused_by_name(tmp_path, old, new, problem):
    f = tmp_path / "rules.toml"
    f.write_text(RULES_FILE.read_text() + NEW_RULE.replace(old, new))
    with pytest.raises(ConfigError, match=problem):
        rules.load(f)
