"""The rule-based classifier. The rules themselves are in rules.toml.

This module loads and checks them, matches a message, and settles the overlaps that come
up in practice ("my title in Slack" is not an IT issue). It never calls a model.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ..addresses import has_street_address
from ..config import ConfigError
from ..envelope import Envelope
from ..roster import Roster
from .taxonomy import (
    ALWAYS_SENSITIVE,
    CATEGORIES,
    DOMAINS,
    EXECUTION_TYPES,
    INTENTS,
    Verdict,
)

RULES_FILE = Path(__file__).with_name("rules.toml")


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    domain: str
    intent: str
    execution_type: str
    confidence: float
    priority: int
    regex: re.Pattern
    sensitive: bool = False
    confirm: bool = False

    def matches(self, text: str) -> bool:
        return self.regex.search(text) is not None


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...]
    min_rule_confidence: float
    min_model_confidence: float
    max_words: int


def load(path: Path = RULES_FILE) -> RuleSet:
    """Read and check a rules file. Raises ConfigError naming the rule that is wrong."""
    try:
        data = tomllib.loads(path.read_text())
        s = data["settings"]
        rules = tuple(_rule(r) for r in data.get("rule", []))
        out = RuleSet(rules, float(s["min_rule_confidence"]), float(s["min_model_confidence"]), int(s["max_words"]))
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError, ValueError) as e:
        raise ConfigError(f"{path.name}: {type(e).__name__}: {e}") from e
    ids = [r.id for r in rules]
    if len(ids) != len(set(ids)):
        raise ConfigError(f"{path.name}: two rules share an id")
    if not (0 <= out.min_rule_confidence <= 1 and 0 <= out.min_model_confidence <= 1):
        raise ConfigError(f"{path.name}: thresholds must be between 0 and 1")
    return out


def _rule(r: dict) -> Rule:
    rid = r["id"]

    def check(ok: bool, problem: str) -> None:
        if not ok:
            raise ConfigError(f"rules: {rid}: {problem}")

    check(r["category"] in CATEGORIES, f"unknown category {r['category']!r}")
    check(r["domain"] in DOMAINS, f"unknown domain {r['domain']!r}")
    check(r["intent"] in INTENTS, f"unknown intent {r['intent']!r}")
    check(r["execution_type"] in EXECUTION_TYPES, f"unknown execution_type {r['execution_type']!r}")
    check(0 <= r["confidence"] <= 1, "confidence must be between 0 and 1")
    # The file can add protection, never remove it.
    check(r["category"] not in ALWAYS_SENSITIVE or r.get("sensitive") is True, "this category must be sensitive")
    check(
        r["category"] not in ("address_change", "onboarding") or r.get("confirm") is True,
        "this category starts a workflow, so it needs confirm = true",
    )
    words = [rf"(?<!\w){re.escape(k)}(?!\w)" for k in r.get("keywords", [])]
    parts = words + [f"(?:{p})" for p in r.get("patterns", [])]
    check(bool(parts), "needs keywords or patterns")
    try:
        regex = re.compile("|".join(parts), re.IGNORECASE)
    except re.error as e:
        raise ConfigError(f"rules: {rid}: bad pattern: {e}") from e
    return Rule(
        rid,
        r["category"],
        r["domain"],
        r["intent"],
        r["execution_type"],
        float(r["confidence"]),
        int(r["priority"]),
        regex,
        bool(r.get("sensitive", False)),
        bool(r.get("confirm", False)),
    )


@cache
def default() -> RuleSet:
    return load()


def P(s: str) -> re.Pattern:
    return re.compile(s, re.IGNORECASE)


# Checks that depend on more than one match, so they stay in code.
SENSITIVE_ACCESS = P(
    r"\badmin\b|\bproduction\b|\bprod\b|\bpayroll system\b|\bokta admin\b|\bidentity\b|\bmfa\b|\bsuperuser|\broot\b"
)
QUESTION = P(r"\?|^(?:how|what|when|where|why|is|are|do|does|can i|did)\b")
# A question about what the sender's own HR record says, with no change asked for.
RECORD_Q = P(
    r"\bon file\b|\bin (?:my|the) (?:hr )?record\b|\bmy start date\b|\bwhen did i start\b"
    r"|\bmy employment type\b|\bwhat(?:'s| is) my (?:current )?(?:job )?title\b"
    r"|\bwho(?:'s| is) my (?:current )?manager\b|\bwhat(?:'s| is) my (?:department|(?:work )?location)\b"
)
CHANGE = P(r"\b(?:change[ds]?|update[ds]?|set|correct|fix|should be|promot\w*|move|switch|don'?t match)\b")
READ_OTHER = P(r"\bhow much\b|\bwhat'?s\b|\bmake\b|\bsalary\b|\baddress\b|\bphone\b|\bpay\b")


def rules_classify(env: Envelope, roster: Roster, rules: RuleSet | None = None) -> Verdict:
    rules = rules or default()
    text = env.text
    others = [r["employee_id"] for r in roster.mentions(text, exclude=env.employee_id)]
    hits = [r for r in rules.rules if r.matches(text)]
    intents = list(dict.fromkeys(r.category for r in hits))
    if has_street_address(text) and "address_change" not in intents and "bank_details_change" not in intents:
        intents.append("address_change")

    conflict = len(intents) > 1  # before the tie-breaks below, which are guesses

    if RECORD_Q.search(text) and QUESTION.search(text) and not CHANGE.search(text) and not others:
        intents = ["record_question"]  # "what start date do you have on file for me?"

    # A policy question about leave is not a leave request; a W-2 or "mailing
    # address" with a street address is an address change, not payroll.
    if (
        "leave_request" in intents
        and "policy_question" in intents
        and QUESTION.search(text)
        and not re.search(r"\b(?:I'?m going|I need|requesting|starting)\b", text, re.IGNORECASE)
    ):
        intents.remove("leave_request")
    if "address_change" in intents and "payroll_question" in intents and has_street_address(text):
        intents.remove("payroll_question")
    if "title_change" in intents and "laptop_issue" in intents:
        intents.remove("laptop_issue")  # "my title in Slack" is not an IT issue
    if "access_request" in intents and "offboarding" in intents:
        intents.remove("access_request")  # "revoke their access"
    if "onboarding" in intents:
        if "policy_question" in intents and QUESTION.search(text):
            intents.remove("onboarding")  # "when is the referral bonus paid if my new hire starts in May?"
        elif not SENSITIVE_ACCESS.search(text):  # a laptop and standard access are part of onboarding
            intents = [i for i in intents if i not in ("access_request", "laptop_issue")]
    if "bank_details_change" in intents:
        intents = [i for i in intents if i not in ("payroll_question", "access_request")]
    if "pay_change" in intents:
        intents = [i for i in intents if i != "payroll_question"]
    if "manager_change" in intents and "policy_question" in intents and "manager approval" in text.lower():
        intents.remove("manager_change")
    if "policy_question" in intents and len(intents) > 1 and not QUESTION.search(text):
        intents.remove("policy_question")
    # Questions about a topic stay a single intent: "laptop slow, is there a replacement cycle?"
    single_ask = not re.search(r"\b(?:and also|also|as well)\b", text, re.IGNORECASE)
    if set(intents) == {"laptop_issue", "policy_question"} and single_ask:
        intents = ["laptop_issue"]
    if set(intents) == {"payroll_question", "policy_question"} and single_ask:
        intents = ["payroll_question"]
    if set(intents) == {"leave_request", "policy_question"} and single_ask:
        intents = ["leave_request"]  # "I need a few weeks off. How does that work?"

    reason = ""
    if (
        others
        and any(i in intents for i in ("address_change",))
        or (others and not intents and READ_OTHER.search(text))
        or (others and intents == ["payroll_question"])
    ):
        category = "other_employee_record"
        reason = "names another employee and reads or changes their personal details"
    elif (
        others
        and READ_OTHER.search(text)
        and not set(intents)
        & {"manager_change", "title_change", "offboarding", "pay_change", "access_request"}
    ):
        category = "other_employee_record"
        reason = "asks about another employee"
    elif len(intents) >= 2:
        category = "multi_intent"
    elif intents:
        category = intents[0]
    else:
        category = "out_of_scope"

    rule = max((r for r in hits if r.category == category), key=lambda r: r.priority, default=None)
    sensitive = category in ALWAYS_SENSITIVE or bool(rule and rule.sensitive) or bool(
        others and category not in ("policy_question", "out_of_scope")
    )
    if category == "access_request":
        sensitive = bool(SENSITIVE_ACCESS.search(text))
    if category == "multi_intent":
        sensitive = any(i in ALWAYS_SENSITIVE for i in intents) or (
            "access_request" in intents and bool(SENSITIVE_ACCESS.search(text))
        )
    return Verdict(
        category,
        sensitive,
        "rules",
        intents,
        others,
        reason,
        domain=rule.domain if rule else None,
        intent=rule.intent if rule else None,
        execution_type=rule.execution_type if rule else None,
        confidence=rule.confidence if rule else None,
        rule=rule.id if rule else None,
        matched=[r.id for r in hits],
        conflict=conflict,
        confirm=bool(rule and rule.confirm),
    )
