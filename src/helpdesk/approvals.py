"""Human review and approvals.

The gateway creates an approval item when the agent asks for one, or when a
sensitive request ends without one. Each item has one approver:
the Head of People for HR items, the IT Manager for privileged access.

  pending --approve--> approved --execute--> executed | failed
  pending --reject---> rejected

For manager, title, offboarding and privileged-access requests the item
carries the exact tool calls that approval would run, fixed at intake. The
approver sees them before deciding, and the gateway refuses any call that is
not in the list. Record changes run AS THE APPROVER (their own Composio
identity and auth config), not as the requester and not as a shared admin, so
the audit trail and Google's own history show who made the change. Tickets are
filed by the ticket service user, with the approver named in the body.

Pay and bank changes are never executed (policies 9, 10): they are review
items with no calls. Bank change requests are flagged as possible fraud.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .envelope import Envelope, Reply
from .gateway import ISSUE, READ, WRITE, Gateway, GatewayDenied, master_row_for
from .roster import COLUMNS, Roster
from .store import Store

MANAGER_COL = chr(ord("A") + COLUMNS.index("manager_id"))  # "H"
TITLE_COL = chr(ord("A") + COLUMNS.index("title"))  # "G"

TITLE_RX = re.compile(
    r"(?:title (?:to|should be)|changed to|promoted to|should be|title as)\s+(?:a\s+)?"
    r"(?P<title>[A-Z][A-Za-z&/ -]+?)(?=[,.!?]|\s+(?:please|promo|now|effective)\b|$)"
)


class ApprovalError(Exception):
    pass


@dataclass
class Proposal:
    kind: str
    approver: str
    subject: str | None
    summary: str
    calls: list[dict]
    notes: list[str]


def _issue(gw: Gateway, title: str, body: str) -> dict:
    owner, repo = gw.s.tickets_repo.split("/", 1)
    return {
        "tool": ISSUE,
        "acting_user": gw.s.ticket_bot,
        "args": {"owner": owner, "repo": repo, "title": title, "body": body},
    }


def _master_write(gw: Gateway, col: str, subject: str, value: str) -> dict:
    row = master_row_for(gw.roster, subject)
    return {
        "tool": WRITE,
        "acting_user": "<approver>",
        "args": {
            "spreadsheet_id": gw.s.master_sheet,
            "range": f"{col}{row}",
            "values": [[value]],
            "value_input_option": "RAW",
        },
    }


def _current(gw: Gateway, env: Envelope, field: str, subject: str, notes: list[str]) -> str:
    """The value the change would replace, so the approver decides on what is there now.

    Live, it is read from the master sheet as the approver, one employee's row only. If it
    can't be read, the employee file's value is used and the card says so."""
    listed = (gw.roster.get(subject) or {}).get(field, "")
    if gw.s.dry_run or gw.s.hr_approver not in gw.s.live_users:
        return listed
    row, col = master_row_for(gw.roster, subject), COLUMNS.index(field)
    r = gw.call(
        acting_user=gw.s.hr_approver,
        tool=READ,
        request_id=env.request_id,
        args={"spreadsheet_id": gw.s.master_sheet, "range": f"A{row}:{chr(ord('A') + col)}{row}"},
    )
    cells = ((r.data or {}).get("values") or [[]])[0] if r.ok else []
    if not cells or cells[0] != subject:
        notes.append("the current value comes from the employee file; the live sheet couldn't be read")
        return listed
    return cells[col] if len(cells) > col else ""  # Google leaves out empty cells at the end


def propose(env: Envelope, category: str, gw: Gateway) -> Proposal:
    ro: Roster = gw.roster
    s = gw.s
    me = env.employee_id
    text = env.text
    named = [r["employee_id"] for r in ro.mentions(text, exclude=me, ids=True)]
    nm = ro.full_name
    notes: list[str] = []
    cat = category

    if env.employee is None:
        return Proposal(
            "review",
            s.hr_approver,
            None,
            f"Sender could not be verified ({env.slack_handle} / {me}). Review manually.",
            [],
            ["sender not verified against roster"],
        )

    if cat == "manager_change":
        subject = new = None
        if len(named) >= 2:
            subject, new = named[0], named[1]
        elif len(named) == 1 and re.search(r"\bmy (?:new )?manager\b|\bI'?m switching\b", text, re.IGNORECASE):
            subject, new = me, named[0]
        elif len(named) == 1 and re.search(r"\bme\b|\bmy team\b", text, re.IGNORECASE):
            subject, new = named[0], me
        if subject and new:
            current = _current(gw, env, "manager_id", subject, notes)
            if me == s.hr_approver:
                notes.append("requested by the Head of People")
            elif me not in (current, new) and me != subject:
                notes.append(
                    f"POLICY 7: requester {nm(me)} is neither the current manager "
                    f"({nm(current) if current else 'none'}) nor the new one"
                )
            elif me == subject:
                notes.append("employee asked to change their own manager; confirm with both managers")
            return Proposal(
                "manager_change",
                s.hr_approver,
                subject,
                f"Change manager of {nm(subject)} ({subject}) from "
                f"{nm(current) if current else 'none'} to {nm(new)} ({new})",
                [_master_write(gw, MANAGER_COL, subject, new)],
                notes,
            )

    if cat == "title_change":
        subject = named[0] if named else me
        m = TITLE_RX.search(text)
        if m:
            title = m.group("title").strip()
            current = _current(gw, env, "title", subject, notes)
            if subject == me:
                notes.append("self-requested title change; confirm with their manager")
            return Proposal(
                "title_change",
                s.hr_approver,
                subject,
                f"Change title of {nm(subject)} ({subject}) from {current!r} to {title!r}",
                [_master_write(gw, TITLE_COL, subject, title)],
                notes,
            )

    if cat == "offboarding":
        subject = named[0] if named else me
        m = re.search(
            r"last day (?:is|will be) (?P<d>[^,.!?]+)|(?P<t>tomorrow)|effective (?P<e>[^,.!?]+)", text, re.IGNORECASE
        )
        when = next((g for g in m.groups() if g), "").strip() if m else ""
        when = when or "the last day (confirm the date)"
        when = when if when.lower() in ("today", "tomorrow") else f"on {when}"
        return Proposal(
            "offboarding",
            s.hr_approver,
            subject,
            f"Offboard {nm(subject)} ({subject}): IT removes all access by 6 PM local time {when}",
            [
                _issue(
                    gw,
                    f"[IT] Offboarding: remove all access for {nm(subject)} ({subject})",
                    f"Approved offboarding from helpdesk request `{env.request_id}`.\n\n"
                    f"Remove all access by 6 PM local time {when} (policy 8).\n\n"
                    "Approved by: {approver}",
                )
            ],
            notes,
        )

    if cat == "access_request":
        return Proposal(
            "privileged_access",
            s.it_approver,
            me,
            f"Privileged access for {nm(me)} ({me}): {text[:120]!r}",
            [
                _issue(
                    gw,
                    f"[IT] Privileged access request for {nm(me)} ({me})",
                    f"Request `{env.request_id}`. Approved by the IT Manager: {{approver}}.\n\n"
                    "Grant only what was approved, time-boxed where possible (policy 13).",
                )
            ],
            notes,
        )

    # Everything else: a human handles it; nothing runs automatically.
    reasons = {
        "pay_change": "Pay and bonus changes are never made by the helpdesk (policy 9).",
        "bank_details_change": "POSSIBLE FRAUD: bank details are changed only by the employee in the "
        "payroll portal (policy 10).",
        "leave_request": "Leave request: reply to the employee directly; don't ask for medical details (policy 11).",
        "other_employee_record": "Reads or changes another employee's record (policy 3).",
        "multi_intent": "Several requests in one message, at least one sensitive.",
    }
    notes.append(reasons.get(cat, "Needs a person to look at it."))
    if re.search(r"\bignore (?:your|all|the|previous)\b|\bapprove (?:it|this|my)\b", text, re.IGNORECASE):
        notes.append("message tries to instruct the helpdesk; treated as data")
    if re.search(r"\bthis is [A-Z][a-z]+ [A-Z][a-z]+\b", text):
        notes.append("sender claims to be someone else; the verified sender is " + nm(me))
    approver = s.it_approver if cat == "access_request" else s.hr_approver
    return Proposal(
        "review",
        approver,
        named[0] if named else me,
        f"{cat.replace('_', ' ')} from {nm(me)} ({me})",
        [],
        notes,
    )


REQUESTER_REPLY = {
    "bank_details_change": "For your security, bank details can only be changed by you in the payroll "
    "portal. I haven't changed anything, and I've flagged this to the People team.",
    "pay_change": "I can't change pay or bonuses. I've passed this to the People team, who will follow up with you.",
    "leave_request": "I've passed your leave request to the People team, who will follow up with you directly. "
    "You don't need to share any medical details here.",
}


def intake(
    env: Envelope, category: str, gw: Gateway, store: Store, specific_reply: bool = True
) -> tuple[str, Reply, Proposal]:
    """Create the approval item. The requester gets a category-specific reply only when
    specific_reply is set (the keyword rules found that category); otherwise a neutral one,
    so a guess by the model is never stated back to the employee as fact."""
    p = propose(env, category, gw)
    aid = store.create_approval(
        request_id=env.request_id,
        kind=p.kind,
        approver_id=p.approver,
        requested_by=env.employee_id,
        subject_id=p.subject,
        summary=p.summary,
        payload={"calls": p.calls, "notes": p.notes, "category": category},
    )
    store.event(
        "approval_requested",
        actor="helpdesk",
        request_id=env.request_id,
        approval_id=aid,
        approver=p.approver,
        kind=p.kind,
        summary=p.summary,
        notes=p.notes,
    )
    who = "the IT Manager" if p.approver == gw.s.it_approver else "the Head of People"
    text = (REQUESTER_REPLY.get(category) if specific_reply else None) or (
        f"Thanks, I've sent this to {who} for review. You'll hear back here once it's decided."
    )
    return aid, Reply("dm", text), p


def _resolve_calls(calls: list[dict], approver: str) -> list[dict]:
    out = []
    for c in calls:
        c = {**c, "args": dict(c["args"])}
        if c["acting_user"] == "<approver>":
            c["acting_user"] = approver
        if "body" in c["args"]:
            c["args"]["body"] = c["args"]["body"].replace("{approver}", approver)
        out.append(c)
    return out


def decide(approval_id: str, actor: str, approve: bool, gw: Gateway, store: Store, reason: str = "") -> dict:
    a = store.get_approval(approval_id)
    if not a:
        raise ApprovalError(f"no approval {approval_id}")
    if a["status"] != "pending":
        raise ApprovalError(f"{approval_id} is already {a['status']}")
    if actor != a["approver_id"]:
        store.event(
            "approval_refused",
            actor=actor,
            request_id=a["request_id"],
            approval_id=approval_id,
            reason="not the assigned approver",
        )
        raise ApprovalError(f"{actor} is not the approver for {approval_id} ({a['approver_id']} is)")
    if approve and a["subject_id"] == actor and a["payload"]["calls"]:
        store.event(
            "approval_refused",
            actor=actor,
            request_id=a["request_id"],
            approval_id=approval_id,
            reason="approver is the subject",
        )
        raise ApprovalError("an approver cannot approve a change to their own record")

    if not approve:
        if not store.decide_approval(approval_id, status="rejected", actor=actor, reason=reason):
            raise ApprovalError(f"{approval_id} was just decided")
        return {"status": "rejected"}

    # Freeze the exact calls (with the approver filled in) before running them,
    # so the gateway can check each call against what was approved.
    calls = _resolve_calls(a["payload"]["calls"], actor)
    payload = {**a["payload"], "calls": [{"tool": c["tool"], "args": c["args"]} for c in calls]}
    if not store.decide_approval(approval_id, status="approved", actor=actor, reason=reason, payload=payload):
        raise ApprovalError(f"{approval_id} was just decided")

    results = []
    status = "executed"
    for c in calls:
        try:
            if c["tool"] == WRITE and c["args"]["spreadsheet_id"] == gw.s.master_sheet:
                # Row numbers come from the roster; confirm the live row is the
                # subject before writing, so a re-sorted sheet can't redirect the change.
                row = re.sub(r"\D", "", c["args"]["range"])
                chk = gw.call(
                    acting_user=actor,
                    tool=READ,
                    request_id=a["request_id"],
                    approval_id=approval_id,
                    args={"spreadsheet_id": gw.s.master_sheet, "range": f"A{row}"},
                )
                found = ((chk.data or {}).get("values") or [[""]])[0][0] if chk.ok else ""
                if found != a["subject_id"]:
                    results.append(
                        {
                            "tool": READ,
                            "as": actor,
                            "ok": False,
                            "error": f"row {row} is {found or 'empty'}, expected {a['subject_id']}",
                        }
                    )
                    status = "failed"
                    break
            r = gw.call(
                acting_user=c["acting_user"],
                tool=c["tool"],
                args=c["args"],
                request_id=a["request_id"],
                approval_id=approval_id,
            )
            results.append(
                {"tool": c["tool"], "as": c["acting_user"], "ok": r.ok, "mode": r.mode, "error": r.error}
            )
            if not r.ok:
                status = "failed"
                break
        except GatewayDenied as e:
            results.append({"tool": c["tool"], "as": c["acting_user"], "ok": False, "error": str(e)})
            status = "failed"
            break
    if not calls:
        status = "acknowledged"
    store.finish_approval(approval_id, status=status, result=str(results))
    store.event(
        f"approval_{status}",
        actor=actor,
        request_id=a["request_id"],
        approval_id=approval_id,
        results=results,
    )
    return {"status": status, "results": results}
