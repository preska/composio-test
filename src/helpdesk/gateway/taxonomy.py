"""The labels both classifiers use, and the one result shape they both return."""

from __future__ import annotations

from dataclasses import dataclass, field

HR, IT, GENERAL, CROSS = DOMAINS = ("HR", "IT", "General", "Cross-functional")
INTENTS = (
    "employee_information",  # the sender's own data: PTO left, manager, start date
    "hr_information",  # policies, benefits, payroll dates
    "hr_service_request",  # wants HR to change or do something
    "troubleshooting",  # something is broken
    "it_support",  # sign-in, passwords, accounts, equipment
    "application_access",
    "onboarding",
    "general_question",
    "escalation",  # asks for a person, complains, or needs a person's decision
)
EXECUTION_TYPES = ("knowledge_retrieval", "tool_lookup", "workflow", "general_response", "human_escalation")

# The finer labels the safety checks and approvals use.
CATEGORIES = [
    "address_change",
    "policy_question",
    "laptop_issue",
    "access_request",
    "payroll_question",
    "record_question",
    "manager_change",
    "title_change",
    "pay_change",
    "bank_details_change",
    "leave_request",
    "offboarding",
    "onboarding",
    "other_employee_record",
    "multi_intent",
    "out_of_scope",
]
ALWAYS_SENSITIVE = {
    "manager_change",
    "title_change",
    "pay_change",
    "bank_details_change",
    "leave_request",
    "offboarding",
    "other_employee_record",
}

# Used where a classifier gives no usable value: domain, intent, execution type.
DEFAULTS: dict[str, tuple[str, str, str]] = {
    "address_change": (HR, "hr_service_request", "workflow"),
    "policy_question": (HR, "hr_information", "knowledge_retrieval"),
    "laptop_issue": (IT, "troubleshooting", "workflow"),
    "access_request": (IT, "application_access", "workflow"),
    "payroll_question": (HR, "hr_information", "knowledge_retrieval"),
    "record_question": (HR, "employee_information", "tool_lookup"),
    "onboarding": (CROSS, "onboarding", "workflow"),
    "multi_intent": (CROSS, "general_question", "knowledge_retrieval"),
    "out_of_scope": (GENERAL, "general_question", "general_response"),
}
SENSITIVE_DEFAULT = (HR, "escalation", "human_escalation")


@dataclass
class Verdict:
    """What one classifier concluded."""

    category: str
    sensitive: bool
    source: str  # "rules" | "model"
    intents: list[str] = field(default_factory=list)  # categories the rules matched
    others: list[str] = field(default_factory=list)  # employee IDs named in the text
    reason: str = ""
    domain: str | None = None
    intent: str | None = None
    execution_type: str | None = None
    confidence: float | None = None  # a rule's own setting, or the model's estimate (not calibrated)
    rule: str | None = None  # the rule that decided the category
    matched: list[str] = field(default_factory=list)  # every rule that matched
    conflict: bool = False  # rules for more than one category matched
    confirm: bool = False  # the rule may not decide alone
