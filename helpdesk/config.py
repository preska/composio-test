"""Settings, loaded once from the environment (.env at the repo root)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "sample-data"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    # Composio auth configs
    sheets_readonly_auth_config: str = _env("SHEETS_READONLY_AUTH_CONFIG_ID")
    sheets_readwrite_auth_config: str = _env("SHEETS_READWRITE_AUTH_CONFIG_ID")
    github_auth_config: str = _env("GITHUB_AUTH_CONFIG_ID")

    # Identities. Composio user ID == Northwind employee ID.
    hr_approver: str = _env("HR_ADMIN_EMPLOYEE_ID", "E1005")  # Malik Moreau, Head of People
    it_approver: str = _env("IT_APPROVER_EMPLOYEE_ID", "E1006")  # Andre Costa, IT Manager
    ticket_bot: str = _env("TICKET_BOT_USER_ID", "ticket_bot")

    # Sheets
    master_sheet: str = _env("SHEET_ADMIN_ID", "dryrun-master-sheet")
    record_sheets: dict[str, str] = field(default_factory=lambda: {
        k: v for k, v in {
            _env("EMPLOYEE_A_ID", "E1010"): _env("SHEET_A_ID"),
            _env("EMPLOYEE_B_ID", "E1030"): _env("SHEET_B_ID"),
        }.items() if v
    })

    # Tickets
    tickets_repo: str = _env("GITHUB_TICKETS_REPO", "example-org/helpdesk-tickets")

    # Model
    ollama_host: str = _env("OLLAMA_HOST", "http://localhost:11434")
    ollama_model: str = _env("OLLAMA_MODEL", "qwen3-8b-32k")

    # Execution. Nothing runs for real unless dry_run is off AND the acting
    # user is listed in LIVE_USERS.
    dry_run: bool = _env("DRY_RUN", "1") != "0"
    live_users: frozenset[str] = frozenset(
        u.strip() for u in _env("LIVE_USERS", "").split(",") if u.strip()
    )

    db_path: Path = Path(_env("HELPDESK_DB", str(ROOT / "data" / "helpdesk.db")))
    # The replay clears its store on every run, so it never shares the live audit log.
    replay_db_path: Path = Path(_env("REPLAY_DB", str(ROOT / "data" / "replay.db")))

    # Replay maps every sample employee onto one of the connected test accounts
    # (assignment: "map each employee ID to one of your test accounts").
    employee_a: str = _env("EMPLOYEE_A_ID", "E1010")
    employee_b: str = _env("EMPLOYEE_B_ID", "E1030")
    map_identities: bool = False

    def record_sheet_for(self, employee_id: str) -> str:
        """The employee's own record sheet. In dry-run, employees without a real
        sheet get a stable placeholder id so the gateway rules still apply."""
        return self.record_sheets.get(employee_id) or f"dryrun-record-{employee_id}"

    def test_account_for(self, identity: str, roster_ids: list[str]) -> str:
        """The connected Composio test account that stands in for an identity.

        Test accounts map to themselves, as does ticket_bot. The IT approver maps to
        the HR admin account, the only connected approver. Every other employee
        maps to Employee A or Employee B, alternating by position in the roster.
        """
        if identity in (self.employee_a, self.employee_b, self.hr_approver, self.ticket_bot):
            return identity
        if identity == self.it_approver:
            return self.hr_approver
        if identity in roster_ids:
            return (self.employee_a, self.employee_b)[roster_ids.index(identity) % 2]
        return identity

    def owner_of_record_sheet(self, sheet_id: str) -> str | None:
        for emp, sid in self.record_sheets.items():
            if sid == sheet_id:
                return emp
        if sheet_id.startswith("dryrun-record-"):
            return sheet_id.removeprefix("dryrun-record-")
        return None


def load_settings(**overrides) -> Settings:
    s = Settings()
    if overrides:
        from dataclasses import replace
        s = replace(s, **overrides)
    return s
