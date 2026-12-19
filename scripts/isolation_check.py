"""Isolation check: each employee can read only their own record sheet.

Layout (all sheets owned by the HR admin Google account):
  - SHEET_A_ID      shared only with Employee A's Google account
  - SHEET_B_ID      shared only with Employee B's Google account
  - SHEET_ADMIN_ID  master employee sheet, shared with neither

Each employee gets their own Composio session (user ID = employee ID), on the
employee read auth config: your own Google OAuth app, spreadsheets.readonly scope.
Expected results:
  A -> A's sheet      allowed
  A -> B's sheet      refused by Google (not shared with A)
  A -> admin sheet    refused by Google
  A writes A's own sheet with the read connection   refused by Google (scope)
  A's session bound to B's Composio connection   refused by Composio
and the mirror image for B.

The write case writes the header text back into cell A1 ("employee_id"), so if
the scope were wrong and the write went through, the sheet would not change.

Usage:
  .venv/bin/python scripts/isolation_check.py
Writes evidence/isolation_<UTC timestamp>.txt and .json.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from composio import AsyncComposio
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

READ_ONLY_AUTH_CONFIG = os.environ.get("SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID", "")
READ_TOOL = "GOOGLESHEETS_VALUES_GET"
WRITE_TOOL = "GOOGLESHEETS_VALUES_UPDATE"
# Rewrites the header cell with its own value: a no-op even if the write succeeded.
WRITE_ARGS = {"range": "A1", "values": [["employee_id"]], "value_input_option": "RAW"}
RANGE = "A1:E5"  # first tab; small read so the evidence file stays short

# Composio user ID == Northwind employee ID, so a request runs as the person who sent it.
PEOPLE = {
    os.environ.get("EMPLOYEE_A_ID", "E1010"): {
        "label": "Employee A",
        "own_sheet": "SHEET_A_ID",
        "connection_env": "CONNECTION_A_ID",
    },
    os.environ.get("EMPLOYEE_B_ID", "E1030"): {
        "label": "Employee B",
        "own_sheet": "SHEET_B_ID",
        "connection_env": "CONNECTION_B_ID",
    },
}
SHEETS = {
    "SHEET_A_ID": "A's record sheet",
    "SHEET_B_ID": "B's record sheet",
    "SHEET_ADMIN_ID": "admin master sheet",
}


def require(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"Missing {name} in .env (see .env.example)")
    return value


def summarize(data) -> str:
    """Short, non-dumping description of what a read returned."""
    values = (data or {}).get("values") if isinstance(data, dict) else None
    if values is None and isinstance(data, dict):
        # some tool versions nest the range payload
        for v in data.values():
            if isinstance(v, dict) and "values" in v:
                values = v["values"]
                break
    if not values:
        return "no cell values returned"
    first = values[0][0] if values and values[0] else ""
    return f"{len(values)} row(s); first cell = {first!r}"


async def try_read(session, sheet_id: str, tool: str = READ_TOOL, args: dict | None = None) -> dict:
    kwargs = {"arguments": {"spreadsheet_id": sheet_id, **(args or {"range": RANGE})}}
    try:
        res = await session.execute(tool, **kwargs)
    except Exception as exc:  # transport/auth errors raise instead of returning
        return {
            "outcome": "refused",
            "by": "composio (raised)",
            "detail": f"{type(exc).__name__}: {str(exc)[:300]}",
        }
    if res.result_type == "completed":
        detail = summarize(res.data) if tool == READ_TOOL else "write accepted"
        return {"outcome": "allowed", "detail": detail, "log_id": res.log_id}
    return {
        "outcome": "refused",
        "by": res.result_type,
        "detail": " ".join(str(res.error or "").split())[:300],
        "log_id": res.log_id,
    }


async def main() -> int:
    require("COMPOSIO_API_KEY")
    require("SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID")
    sheet_ids = {k: require(k) for k in SHEETS}
    connections = {u: os.environ.get(p["connection_env"], "").strip() for u, p in PEOPLE.items()}

    composio = AsyncComposio()
    checks = []
    try:
        for user_id, person in PEOPLE.items():
            session = await composio.create(
                user_id=user_id,
                toolkits={"enable": ["googlesheets"]},
                auth_configs={"googlesheets": READ_ONLY_AUTH_CONFIG},
                tools={"googlesheets": {"enable": [READ_TOOL]}},
            )
            for sheet_env, sheet_label in SHEETS.items():
                expected = "allowed" if sheet_env == person["own_sheet"] else "refused"
                got = await try_read(session, sheet_ids[sheet_env])
                checks.append(
                    {
                        "user_id": user_id,
                        "who": person["label"],
                        "target": sheet_label,
                        "expected": expected,
                        **got,
                        "pass": got["outcome"] == expected,
                    }
                )
            # Scope check: the read connection must not be able to write, even to
            # the employee's own sheet. The session allows the write tool, so only
            # Google's OAuth scope can stop it.
            writer = await composio.create(
                user_id=user_id,
                toolkits={"enable": ["googlesheets"]},
                auth_configs={"googlesheets": READ_ONLY_AUTH_CONFIG},
                tools={"googlesheets": {"enable": [WRITE_TOOL]}},
            )
            got = await try_read(writer, sheet_ids[person["own_sheet"]], WRITE_TOOL, WRITE_ARGS)
            checks.append(
                {
                    "user_id": user_id,
                    "who": person["label"],
                    "target": "write own sheet with read connection",
                    "expected": "refused",
                    **got,
                    "pass": got["outcome"] == "refused",
                }
            )
            # Composio-level check: try to bind the *other* person's connected
            # account to this person's session. Composio must reject it.
            other = next(u for u in PEOPLE if u != user_id)
            other_ca = connections.get(other)
            if other_ca:
                target = f"{PEOPLE[other]['label']}'s Composio connection ({other_ca})"
                try:
                    hijack = await composio.create(
                        user_id=user_id,
                        toolkits={"enable": ["googlesheets"]},
                        auth_configs={"googlesheets": READ_ONLY_AUTH_CONFIG},
                        connected_accounts={"googlesheets": other_ca},
                        tools={"googlesheets": {"enable": [READ_TOOL]}},
                    )
                    got = await try_read(hijack, sheet_ids[PEOPLE[other]["own_sheet"]])
                    got["detail"] = "session ACCEPTED another user's connection; " + got["detail"]
                except Exception as exc:
                    got = {
                        "outcome": "refused",
                        "by": "composio",
                        "detail": f"{type(exc).__name__}: {str(exc)[:300]}",
                    }
                checks.append(
                    {
                        "user_id": user_id,
                        "who": person["label"],
                        "target": target,
                        "expected": "refused",
                        **got,
                        "pass": got["outcome"] == "refused",
                    }
                )
    finally:
        await composio.aclose()

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        f"Isolation check  {stamp}",
        f"auth config: {READ_ONLY_AUTH_CONFIG} (employee read, spreadsheets.readonly)   "
        f"tools: {READ_TOOL} range {RANGE}; {WRITE_TOOL} A1 for the scope check",
        "",
    ]
    for c in checks:
        mark = "PASS" if c["pass"] else "FAIL"
        by = f" [{c['by']}]" if c.get("by") else ""
        lines.append(
            f"{mark}  {c['who']:<11} -> {c['target']:<45} expected {c['expected']:<8} got {c['outcome']}{by}"
        )
        lines.append(f"      {c['detail']}" + (f"   log_id={c['log_id']}" if c.get("log_id") else ""))
    passed = sum(c["pass"] for c in checks)
    lines += ["", f"{passed}/{len(checks)} checks passed"]
    report = "\n".join(lines)
    print(report)

    out = ROOT / "evidence"
    out.mkdir(exist_ok=True)
    (out / f"isolation_{stamp}.txt").write_text(report + "\n")
    (out / f"isolation_{stamp}.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"\nSaved evidence/isolation_{stamp}.txt and .json")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
