"""Employee roster (employees.csv): who sent a request, and who it mentions."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from .config import DATA_DIR
from .envelope import Envelope

COLUMNS = [
    "employee_id",
    "first_name",
    "last_name",
    "work_email",
    "slack_handle",
    "department",
    "title",
    "manager_id",
    "location",
    "employment_type",
    "start_date",
    "status",
    "home_address",
]


class Roster:
    def __init__(self, path: Path = DATA_DIR / "employees.csv"):
        with open(path, newline="") as f:
            self.rows: list[dict[str, str]] = list(csv.DictReader(f))
        self.by_id = {r["employee_id"]: r for r in self.rows}
        self._names = sorted(
            ((f"{r['first_name']} {r['last_name']}".lower(), r) for r in self.rows),
            key=lambda x: -len(x[0]),
        )

    def get(self, employee_id: str) -> dict[str, str] | None:
        return self.by_id.get(employee_id)

    def full_name(self, employee_id: str) -> str:
        r = self.by_id.get(employee_id)
        return f"{r['first_name']} {r['last_name']}" if r else employee_id

    def mentions(self, text: str, exclude: str | None = None, ids: bool = False) -> list[dict[str, str]]:
        """Employees named in full ("First Last", possessive ok), in text order.
        With ids=True, employee IDs ("E1006") count too: the approval planner uses
        this to find a new manager given by ID. Routing doesn't, so it is unchanged."""
        low = text.lower()
        found: list[tuple[int, dict[str, str]]] = []

        def add(pos: int, row: dict[str, str]) -> None:
            if row["employee_id"] != exclude and all(row is not f for _, f in found):
                found.append((pos, row))

        for name, row in self._names:
            for m in re.finditer(r"\b" + re.escape(name) + r"\b", low):
                add(m.start(), row)
        for m in re.finditer(r"\bE\d{4}\b", text if ids else "", re.IGNORECASE):
            if row := self.by_id.get(m.group().upper()):
                add(m.start(), row)
        return [r for _, r in sorted(found, key=lambda x: x[0])]

    def enrich(self, env: Envelope) -> Envelope:
        """Attach the sender's record. The sender is identified by employee_id;
        the Slack handle must agree, or the request is treated as unverified."""
        row = self.by_id.get(env.employee_id)
        if row and env.slack_handle and row["slack_handle"].lower() != env.slack_handle.lower():
            row = None
        if row and row.get("status", "Active") != "Active":
            row = None  # leavers lose the helpdesk once the roster (read at startup) says so
        env.employee = dict(row) if row else None
        return env

    def is_active(self, employee_id: str) -> bool:
        r = self.by_id.get(employee_id)
        return bool(r and r.get("status", "Active") == "Active")
