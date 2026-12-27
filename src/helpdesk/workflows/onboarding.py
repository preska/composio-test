"""Onboarding, the HR + IT example: one task for each team, and nothing else.

1. A review item asks the People team to confirm who is joining, their role and start date.
2. A ticket asks IT to prepare equipment and standard accounts once that is confirmed.

It creates no accounts, records or access, so anyone may start it. PROTOTYPE: a real one
would start from the HR system's new-hire record and track both tasks to the end.
"""

from __future__ import annotations

from ..envelope import Envelope, Reply
from ..gateway.access import ISSUE
from ..gateway.access import Access as Gateway


def run(env: Envelope, gw: Gateway) -> tuple[Reply, str, dict]:
    me, name = env.employee_id, gw.roster.full_name(env.employee_id)
    task = gw.store.create_approval(
        request_id=env.request_id,
        kind="onboarding",
        approver_id=gw.s.hr_approver,
        requested_by=me,
        subject_id=None,
        summary=f"New employee onboarding, requested by {name}",
        payload={
            "calls": [],
            "notes": ["Confirm the new employee's name, role, manager and start date, then tell IT."],
            "category": "onboarding",
        },
    )
    gw.store.event("handoff", actor="gateway", request_id=env.request_id, approval_id=task, note="onboarding")

    owner, repo = gw.s.tickets_repo.split("/", 1)
    ticket = gw.call(
        acting_user=gw.s.ticket_bot,
        tool=ISSUE,
        request_id=env.request_id,
        args={
            "owner": owner,
            "repo": repo,
            "title": "[IT] Onboarding: prepare equipment and standard accounts",
            "body": (
                f"Requested by {name} ({me}). Details: helpdesk request `{env.request_id}`.\n\n"
                "Wait for the People team to confirm the new employee before granting anything. "
                "Admin or production access needs its own approval (policy 13)."
            ),
        },
    )
    extra = {"people_task": task, "ticket": (ticket.data or {}).get("html_url", "") if ticket.ok else ""}
    if not ticket.ok:
        gw.store.event("ticket_failed", actor="helpdesk", request_id=env.request_id, error=ticket.error)
        return (
            Reply(
                "thread",
                "I've asked the People team to start onboarding, but I couldn't open the IT ticket. "
                "I've logged the failure for follow-up.",
            ),
            "People task created; IT ticket failed",
            extra,
        )
    return (
        Reply(
            "thread",
            "I've started onboarding with both teams. The People team will confirm the new employee's name, "
            "role and start date with you, and IT has a ticket to prepare equipment and accounts.",
        ),
        "People task and IT ticket created",
        extra,
    )
