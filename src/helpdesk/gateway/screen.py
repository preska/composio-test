"""The decision engine: combines the rules (rules.py) and the model (model_classifier.py).

The rules run on every message. They decide alone when:
  * the match is sensitive, or the sender can't be verified: a person will handle it, or
  * one clear, harmless topic matched with high confidence, in one short sentence.
Everything else also goes to the model: no match, a weak match, several topics, a named
colleague, a follow-up, or a match that would start a workflow.

When both ran, they are combined to fail safe:
  * sensitive  = rules.sensitive OR model.sensitive
  * category   = the shared answer when they agree; otherwise the sensitive
                 one if only one side is sensitive; otherwise the rules' answer

The result says which method decided and why. policy.py turns it into a route. The
confidence can make the router ask a question; it never lets a request skip review.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from ..envelope import Envelope
from ..llm import Claude, ModelUnavailable
from ..roster import Roster
from .model import AuditedModel
from .model_classifier import model_classify
from .rules import RuleSet, default, rules_classify
from .taxonomy import DEFAULTS, GENERAL, SENSITIVE_DEFAULT, Verdict

RULES, LLM = "Rules", "LLM"
_MORE_THAN_ONE_PART = re.compile(r"[.?!\n]\s*\w|\b(?:and|also|plus|but)\b", re.IGNORECASE)


@dataclass
class Screen:
    category: str
    sensitive: bool
    agreed: bool  # False when the model was needed and didn't confirm the rules' category
    rules: Verdict | None = None
    model: Verdict | None = None
    model_ms: int = 0
    model_failed: bool = False  # the model classifier was called but couldn't be reached
    why: str = ""  # why this method decided
    follow_up: bool = False
    min_model_confidence: float = 0.0

    @property
    def rules_found_category(self) -> bool:
        """The keyword rules, not only the model, put the request in this category."""
        return self.rules is not None and self.rules.category == self.category

    @property
    def method(self) -> str:
        return LLM if self.model else RULES

    @property
    def unsure(self) -> bool:
        """The model isn't confident, and no rule for the same topic backs it up."""
        m = self.model
        backed = self.agreed and self.category != "out_of_scope"
        return bool(m and m.confidence is not None and m.confidence < self.min_model_confidence and not backed)

    def classification(self) -> dict:
        """The one output shape, whichever method decided. Gaps are filled with the
        category's usual values. "General" from the model doesn't override a topic the rules found."""
        v = self.model or self.rules
        # The rules say out_of_scope when nothing matches, so the model's category is better.
        category = self.model.category if self.model and self.category == "out_of_scope" else self.category
        domain, intent, execution = DEFAULTS.get(category, SENSITIVE_DEFAULT)
        if v and v.domain and not (self.model and v.domain == GENERAL and domain != GENERAL):
            domain, intent, execution = v.domain, v.intent or intent, v.execution_type or execution
        return {
            "method": self.method,
            "matched_rule": self.rules.rule if self.rules else None,
            "domain": domain,
            "intent": intent,
            "execution_type": execution,
            "confidence": v.confidence if v else None,
            "why": self.why,
        }

    def detail(self) -> dict:
        return {
            "rules": asdict(self.rules) if self.rules else None,
            "model": asdict(self.model) if self.model else None,
            "agreed": self.agreed,
            "model_failed": self.model_failed,
        }

    def summary(self) -> dict:
        return {"category": self.category, "sensitive": self.sensitive, "agreed": self.agreed}


def why_model(rv: Verdict, env: Envelope, rules: RuleSet) -> str:
    """Why the rules can't decide alone, or "" when they can."""
    if env.employee is None or rv.sensitive:
        return ""  # a person handles it either way
    if env.follow_up:
        return "follow-up: needs the earlier message"
    if rv.conflict:
        return "several rules matched: " + ", ".join(rv.matched)
    if rv.category == "out_of_scope":
        return "no rule matched"
    if rv.confirm:
        return "starts a workflow, so the model must confirm"
    if rv.confidence is None:
        return "no single rule covers it"
    if rv.confidence < rules.min_rule_confidence:
        return f"weak match: rule confidence {rv.confidence:.0%}, needs {rules.min_rule_confidence:.0%}"
    if rv.others:
        return "names another employee"
    if len(env.text.split()) > rules.max_words or _MORE_THAN_ONE_PART.search(env.text.strip()):
        return "long, or has more than one part"
    return ""


def screen(env: Envelope, roster: Roster, llm: Claude | AuditedModel | None, rules: RuleSet | None = None) -> Screen:
    """Classify a request. Fails safe: either classifier can mark it sensitive, and
    an unverified sender is always sensitive."""
    rules = rules or default()
    rv = rules_classify(env, roster, rules)
    why = why_model(rv, env, rules)
    mv, ms, failed = None, 0, False
    if why and llm is not None:
        try:
            mv, ms = model_classify(env, llm)
        except ModelUnavailable:
            failed = True  # policy.route() sends the request to a person

    if mv is None:
        agreed = not why
        category, sensitive = rv.category, rv.sensitive
    else:
        agreed = rv.category == mv.category
        sensitive = rv.sensitive or mv.sensitive
        if agreed:
            category = rv.category
        elif mv.sensitive and not rv.sensitive:
            category = mv.category
        else:
            category = rv.category
    if env.employee is None:
        sensitive = True  # sender not on the roster, inactive, or handle mismatch
        why = "sender not verified"
    elif not why:
        why = "sensitive rule: a person handles it" if rv.sensitive else f"clear match for rule {rv.rule}"
    elif mv is None:
        why += "; model unavailable"
    return Screen(category, sensitive, agreed, rv, mv, ms, failed, why, env.follow_up, rules.min_model_confidence)
