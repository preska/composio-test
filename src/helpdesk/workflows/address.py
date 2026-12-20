"""Address change (policies 4, 5, 6), run as the employee who asked.

1. Extract the new address and any effective date from the message.
2. Read the employee's own record sheet (as them) and check it is theirs and
   laid out as expected.
3. Write only the home_address cell (as them).
4. Open a ticket for the People team to update payroll and benefits (as the
   ticket service user). The ticket names the employee but not the address:
   the repo is public, and personal details stay out of public places.
5. Confirm to the employee by DM.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from ..envelope import Envelope, Reply
from ..gateway.access import (
    ADDRESS_COL,
    ISSUE,
    READ,
    RECORD_ROW,
    WRITE,
    values_to_records,
)
from ..gateway.access import Access as Gateway

ADDRESS = re.compile(
    r"(?P<street>\d{2,6}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Way|Place|Pl|Court|Ct|Lane|Ln|Parkway|Pkwy)\.?)"
    r"(?P<unit>,?\s*(?i:apt|unit|suite|#)\s*[\w-]+)?"
    r",\s*(?P<city>[A-Z][A-Za-z .'-]+?),\s*(?P<state>[A-Z]{2})\s+(?P<zip>\d{5})"
    r"(?:\s*\((?P<unit2>(?i:apt|unit|suite)[^)]*)\))?",
)
MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}


def extract_address(text: str) -> str | None:
    m = ADDRESS.search(text)
    if not m:
        return None
    unit = (m.group("unit") or "").strip(" ,") or (m.group("unit2") or "")
    street = m.group("street") + (f" {unit}" if unit else "")
    return f"{street}, {m.group('city').strip()}, {m.group('state')} {m.group('zip')}"


def extract_effective_date(text: str, received_at: str) -> date | None:
    """Future date phrases relative to when the message was received."""
    recv = datetime.fromisoformat(received_at).date()
    low = text.lower()
    m = re.search(
        r"\b(?:effective|starting|from|on|as of)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b",
        low,
    )
    if m:
        d = date(recv.year, MONTHS[m.group(1)], int(m.group(2)))
        if d < recv - timedelta(days=60):  # "Jan 6" said in December means next year
            d = d.replace(year=recv.year + 1)
        return d
    m = re.search(r"\bon the (\d{1,2})(?:st|nd|rd|th)\b", low)
    if m:
        day = int(m.group(1))
        y, mo = recv.year, recv.month
        if day <= recv.day:
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
        return date(y, mo, day)
    if re.search(r"\bnext month\b", low):
        return date(recv.year + 1, 1, 1) if recv.month == 12 else date(recv.year, recv.month + 1, 1)
    if re.search(r"\bnext week\b", low):
        return recv + timedelta(days=7 - recv.weekday())
    return None


class AddressChangeFailed(Exception):
    pass


def run(env: Envelope, gw: Gateway) -> tuple[Reply, str, dict]:
    me = env.employee_id
    s = gw.s
    address = extract_address(env.text)
    if not address:
        return (
            Reply(
                "dm",
                "I can update your home address. Please send the full address, "
                "including street, city, state and ZIP.",
            ),
            "asked for full address",
            {},
        )
    eff = extract_effective_date(env.text, env.received_at)
    recv = datetime.fromisoformat(env.received_at).date()
    future = eff is not None and eff > recv

    sheet = s.record_sheet_for(me)
    read = gw.call(
        acting_user=me, tool=READ, request_id=env.request_id, args={"spreadsheet_id": sheet, "range": "A1:Z2"}
    )
    if not read.ok:
        raise AddressChangeFailed("could not read own record: " + (read.error or ""))
    values = (read.data or {}).get("values") or []
    recs = values_to_records(values)
    header = values[0] if values else []
    col_ok = (
        len(header) > ord(ADDRESS_COL) - ord("A") and header[ord(ADDRESS_COL) - ord("A")] == "home_address"
    )
    if not recs or recs[0].get("employee_id") != me or not col_ok:
        raise AddressChangeFailed("record sheet is not this employee's, or its layout changed")
    old = recs[0].get("home_address", "")

    write = gw.call(
        acting_user=me,
        tool=WRITE,
        request_id=env.request_id,
        args={
            "spreadsheet_id": sheet,
            "range": f"{ADDRESS_COL}{RECORD_ROW}",
            "values": [[address]],
            "value_input_option": "RAW",
        },
    )
    if not write.ok:
        raise AddressChangeFailed("address write failed: " + (write.error or "unknown error"))

    owner, repo = s.tickets_repo.split("/", 1)
    name = gw.roster.full_name(me)
    eff_line = f"Effective date: {eff.isoformat()}" if eff else "Effective date: immediately"
    ticket = gw.call(
        acting_user=s.ticket_bot,
        tool=ISSUE,
        request_id=env.request_id,
        args={
            "owner": owner,
            "repo": repo,
            "title": f"[People] Address change for {name} ({me}): update payroll and benefits",
            "body": (
                f"{name} ({me}) updated their home address in their HR record via helpdesk "
                f"request `{env.request_id}`.\n\n{eff_line}\n\n"
                "Please update payroll and benefits to match the HR record. The address is "
                "not repeated here: personal details stay out of public places (policy 4)."
            ),
        },
    )
    url = (ticket.data or {}).get("html_url", "") if ticket.ok else ""

    when = f", effective {eff:%B %-d, %Y}" if future else ""
    extra = {
        "old_address_present": bool(old),
        "effective_date": eff.isoformat() if eff else None,
        "ticket": url,
    }
    if not ticket.ok:
        # The record is already updated; the follow-up for payroll and benefits is
        # what failed. Record it and tell the employee the change is not finished.
        gw.store.event("ticket_failed", actor="helpdesk", request_id=env.request_id, error=ticket.error)
        extra["ticket_error"] = ticket.error
        reply = Reply(
            "dm",
            f"Your home address in your HR record is now {address}{when}. I couldn't "
            "open the request for the People team to update payroll and benefits, "
            "so that step is not done yet. I've logged the failure for follow-up.",
        )
        return reply, "address updated; People ticket failed", extra
    reply = Reply(
        "dm",
        f"Done: your home address is now {address}{when}. I've asked the People "
        f"team to update payroll and benefits{f' ({url})' if url else ''}.",
    )
    return reply, "address updated", extra
