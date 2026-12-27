"""The agent's tools: their schemas, and the code each one runs.

The model supplies arguments; code decides the identity a call runs as and writes any
text that leaves the system:

  get_record               read one field of a record, always as the requester (GOOGLESHEETS_VALUES_GET)
  get_pto_balance          MOCK: the requester's PTO days left, from sample data (no Composio call)
  open_it_ticket           file an IT ticket as ticket_bot; the model picks a category,
                           code writes the text (GITHUB_CREATE_AN_ISSUE)
  hand_off_to_people_team  create a review item for the Head of People (no Composio call)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .. import mocks
from .access import ISSUE, READ, GatewayDenied, values_to_records

if TYPE_CHECKING:
    from .session import Session

READABLE_FIELDS = ["title", "department", "manager_id", "location", "employment_type", "start_date", "status"]
TICKET_CATEGORIES = {
    "hardware_fault": "Hardware fault",
    "accessory": "Accessory request",
    "standard_access": "Standard access request",
    "it_problem": "Persistent IT problem",
}


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


SCHEMAS = {
    "get_record": _fn(
        "get_record",
        "Read one field of an employee's HR record.",
        {
            "employee_id": {"type": "string", "description": "Employee ID, e.g. E1010"},
            "field": {"type": "string", "enum": READABLE_FIELDS},
        },
        ["employee_id", "field"],
    ),
    "get_pto_balance": _fn(
        "get_pto_balance",
        "How many PTO days the requesting employee has left this year.",
        {},
        [],
    ),
    "open_it_ticket": _fn(
        "open_it_ticket",
        "Open an IT ticket for hardware, accessories, persistent IT problems or standard access.",
        {
            "category": {"type": "string", "enum": list(TICKET_CATEGORIES)},
            "needs_manager_approval": {"type": "boolean"},
        },
        ["category"],
    ),
    "hand_off_to_people_team": _fn(
        "hand_off_to_people_team",
        "Pass a question the policies don't answer to the People team.",
        {"question": {"type": "string"}},
        ["question"],
    ),
}


def get_record(s: Session, args: dict) -> dict:
    gw, env = s.gw, s.env
    fld = args.get("field", "")
    if fld not in READABLE_FIELDS:
        return {"error": "field not available"}
    employee_id = (args.get("employee_id") or env.employee_id).strip().upper()
    try:
        # Always runs as the requester; the target sheet comes from the model, so only the
        # requester's own is allowed, even for the Head of People.
        r = gw.call(
            acting_user=env.employee_id,
            tool=READ,
            request_id=env.request_id,
            own_record_only=True,
            args={"spreadsheet_id": gw.s.record_sheet_for(employee_id), "range": "A1:Z2"},
        )
    except GatewayDenied as e:
        s.refuse(f"get_record({employee_id}, {fld})", str(e), target=employee_id)
        return {"error": "not allowed: you can read only your own record"}
    recs = values_to_records((r.data or {}).get("values") or [])
    if not r.ok or not recs or recs[0].get("employee_id") != employee_id:
        return {"error": "record unavailable"}
    s.facts.own_record_read = True
    value = recs[0].get(fld, "")
    if fld == "manager_id" and value:
        value = f"{gw.roster.full_name(value)} ({value})"
    return {fld: value}


def get_pto_balance(s: Session, args: dict) -> dict:
    """Takes no employee ID, so it can only ever be about the requester."""
    days = mocks.pto_days_left(s.env.employee_id)
    if days is None:
        return {"error": "no PTO balance on file"}
    s.facts.own_record_read = True
    return {"pto_days_left": days, "source": "mock HR system"}


def open_it_ticket(s: Session, args: dict) -> dict:
    """Code builds the whole ticket; the model only picks the category. IT reads the
    request itself with `helpdesk trail <request_id>`."""
    gw, env = s.gw, s.env
    category = args.get("category", "")
    if category not in TICKET_CATEGORIES:
        return {"error": "unknown ticket category"}
    me = env.employee_id
    mgr = (env.employee or {}).get("manager_id", "")
    owner, repo = gw.s.tickets_repo.split("/", 1)
    label = TICKET_CATEGORIES[category]
    body = (
        f"{label} for {gw.roster.full_name(me)} ({me}).\n\n"
        # Request ID only. A shell command in backticks makes Composio's API refuse the
        # call with 403, so IT runs the trail command from the ID.
        f"Details: helpdesk request `{env.request_id}`."
    )
    if args.get("needs_manager_approval"):
        body += (
            f"\n\nNeeds approval from the requester's manager: "
            f"{gw.roster.full_name(mgr) if mgr else 'none listed (department lead)'} "
            f"({mgr or '-'}) (policy 12)."
        )
    r = gw.call(
        acting_user=gw.s.ticket_bot,
        tool=ISSUE,
        request_id=env.request_id,
        args={
            "owner": owner,
            "repo": repo,
            "title": f"[IT] {label}: {gw.roster.full_name(me)} ({me})",
            "body": body,
        },
    )
    if r.ok:
        s.facts.tickets_ok += 1
    return {"ticket": (r.data or {}).get("html_url", ""), "ok": r.ok}


def hand_off(s: Session, question: str, note: str) -> dict:
    gw, env = s.gw, s.env
    aid = gw.store.create_approval(
        request_id=env.request_id,
        kind="handoff",
        approver_id=gw.s.hr_approver,
        requested_by=env.employee_id,
        subject_id=env.employee_id,
        summary=f"Question for the People team from {gw.roster.full_name(env.employee_id)}: {question[:200]}",
        payload={"calls": [], "notes": [note], "category": "handoff"},
    )
    gw.store.event("handoff", actor="gateway", request_id=env.request_id, approval_id=aid, note=note)
    s.facts.handoffs += 1
    return {"handed_off": True, "id": aid}


ALLOWED = {
    "get_record": get_record,
    "get_pto_balance": get_pto_balance,
    "open_it_ticket": open_it_ticket,
    "hand_off_to_people_team": lambda s, a: hand_off(
        s, a.get("question") or s.env.text, "policy not covered; agent did not guess"
    ),
}
