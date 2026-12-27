"""Settings, loaded once from the environment (.env at the repo root)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# The repository root (src/helpdesk/config.py -> repo). The package is installed in
# editable mode, so .env, sample-data/, data/ and evidence/ are found there.
ROOT = Path(__file__).resolve().parents[2]


def rel(path: Path) -> str:
    """Path relative to the repository when it is inside it, otherwise in full."""
    path = Path(path).resolve()
    return str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "sample-data"

# The compose.yaml database, reachable from this machine only.
LOCAL_DATABASE_URL = "postgresql://helpdesk_app:helpdesk_local@127.0.0.1:5433/helpdesk"


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


class ConfigError(RuntimeError):
    """Live execution was asked for, but required settings are missing or malformed."""


_PLACEHOLDER_REPO = "example-org/helpdesk-tickets"
# Values that mean "not filled in yet": the code's default and .env.example's sample.
_PLACEHOLDER_REPOS = {_PLACEHOLDER_REPO, "owner/repo"}


def _is_id(value: str, prefix: str) -> bool:
    """A Composio ID such as ac_1a2B or ca_x9Y8, not a placeholder such as ac_..."""
    return re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]+", value) is not None


def _is_token(value: str, prefix: str) -> bool:
    """A Slack token such as xoxb-123-abc, not the placeholder xoxb-..."""
    return value.startswith(prefix) and len(value) > len(prefix) and "..." not in value


def _slack_user_map_ok(raw: str) -> bool:
    pairs = [p.strip() for p in raw.split(",") if p.strip()]
    return bool(pairs) and all(re.fullmatch(r"[UW][A-Z0-9]+:\S+", p) for p in pairs)


def env_source(name: str) -> str:
    """Where a variable's value comes from: "unset", ".env" or "shell".

    load_dotenv never overrides a variable the shell already exports, so a key in
    the shell silently wins over .env. Only the source is returned, never a value.
    """
    from dotenv import dotenv_values

    current = _env(name)
    if not current:
        return "unset"
    in_file = (dotenv_values(ROOT / ".env").get(name) or "").strip()
    return ".env" if in_file == current else "shell"


@dataclass(frozen=True)
class Settings:
    # Composio auth configs. Employees hold two Sheets connections:
    #  - employee read: your own Google OAuth app, spreadsheets.readonly scope only,
    #    so Google itself refuses any write made with it;
    #  - employee write: used only for the address workflow's single-cell write.
    sheets_employee_read_auth_config: str = _env("SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID")
    sheets_employee_write_auth_config: str = _env("SHEETS_EMPLOYEE_WRITE_AUTH_CONFIG_ID")
    sheets_readwrite_auth_config: str = _env("SHEETS_READWRITE_AUTH_CONFIG_ID")
    github_auth_config: str = _env("GITHUB_AUTH_CONFIG_ID")

    # Connected accounts (ca_...), one per identity and purpose. Each live session is
    # pinned to exactly one of these, so Composio never has to choose between an
    # employee's read and write connections.
    connection_a_read: str = _env("CONNECTION_A_ID")
    connection_b_read: str = _env("CONNECTION_B_ID")
    connection_a_write: str = _env("CONNECTION_A_WRITE_ID")
    connection_b_write: str = _env("CONNECTION_B_WRITE_ID")
    connection_hr_admin: str = _env("CONNECTION_ADMIN_ID")
    connection_ticket_bot: str = _env("CONNECTION_TICKET_BOT_ID")

    # Identities. Composio user ID == Northwind employee ID.
    hr_approver: str = _env("HR_ADMIN_EMPLOYEE_ID", "E1005")  # Malik Moreau, Head of People
    it_approver: str = _env("IT_APPROVER_EMPLOYEE_ID", "E1006")  # Andre Costa, IT Manager
    ticket_bot: str = _env("TICKET_BOT_USER_ID", "ticket_bot")

    # Sheets
    master_sheet: str = _env("SHEET_ADMIN_ID") or "dryrun-master-sheet"
    record_sheets: dict[str, str] = field(
        default_factory=lambda: {
            k: v
            for k, v in {
                _env("EMPLOYEE_A_ID", "E1010"): _env("SHEET_A_ID"),
                _env("EMPLOYEE_B_ID", "E1030"): _env("SHEET_B_ID"),
            }.items()
            if v
        }
    )

    # Tickets
    tickets_repo: str = _env("GITHUB_TICKETS_REPO", "example-org/helpdesk-tickets")

    # Model
    # Credentials come from ANTHROPIC_API_KEY or an `ant auth login` profile.
    anthropic_model: str = _env("ANTHROPIC_MODEL", "claude-haiku-5-5")
    # Where model calls go, in order: the first that answers is used. Bedrock and
    # Vertex use their own model IDs, so those are never guessed.
    model_providers: tuple[str, ...] = tuple(
        p.strip().lower() for p in _env("MODEL_PROVIDERS", "anthropic").split(",") if p.strip()
    )
    bedrock_model: str = _env("BEDROCK_MODEL")
    bedrock_region: str = _env("BEDROCK_REGION", _env("AWS_REGION"))
    vertex_model: str = _env("VERTEX_MODEL")
    vertex_region: str = _env("VERTEX_REGION")
    vertex_project: str = _env("VERTEX_PROJECT")

    # Execution. Nothing runs for real unless dry_run is off AND the acting
    # user is listed in LIVE_USERS.
    dry_run: bool = _env("DRY_RUN", "1") != "0"
    live_users: frozenset[str] = frozenset(u.strip() for u in _env("LIVE_USERS", "").split(",") if u.strip())

    # PostgreSQL, as the application role. repr=False: the URL can hold a password.
    # "iam" signs in to Amazon RDS with the AWS identity instead of a password.
    database_url: str = field(default=_env("DATABASE_URL") or LOCAL_DATABASE_URL, repr=False)
    database_auth: str = _env("DATABASE_AUTH", "password").lower()

    # Replay maps every sample employee onto one of the connected test accounts
    # (assignment: "map each employee ID to one of your test accounts").
    employee_a: str = _env("EMPLOYEE_A_ID", "E1010")
    employee_b: str = _env("EMPLOYEE_B_ID", "E1030")
    map_identities: bool = False

    # Replays and the demo clear their tables first, so each has its own database next to
    # the main one, and the audit log is never within their reach.
    @property
    def replay_database_url(self) -> str:
        return self._sibling_database("replay")

    @property
    def demo_database_url(self) -> str:
        return self._sibling_database("demo")

    def _sibling_database(self, suffix: str) -> str:
        from psycopg.conninfo import conninfo_to_dict, make_conninfo

        return make_conninfo(self.database_url, dbname=f"{conninfo_to_dict(self.database_url)['dbname']}_{suffix}")

    def connection_for(self, acting_user: str, purpose: str) -> str:
        """The one connected account a live call runs on. purpose is "read", "write",
        "admin" or "github". Returns "" when none is configured; the call then fails."""
        if purpose == "github":
            return self.connection_ticket_bot if acting_user == self.ticket_bot else ""
        if purpose == "admin":
            return self.connection_hr_admin if acting_user == self.hr_approver else ""
        pins = {
            (self.employee_a, "read"): self.connection_a_read,
            (self.employee_b, "read"): self.connection_b_read,
            (self.employee_a, "write"): self.connection_a_write,
            (self.employee_b, "write"): self.connection_b_write,
        }
        return pins.get((acting_user, purpose), "")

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

    def providers(self) -> list:
        """The model providers to try, in order. Raises ConfigError naming any
        missing setting, never its value."""
        from .llm import PROVIDERS, Provider

        out, missing = [], []
        for name in self.model_providers:
            if name == "anthropic":
                out.append(Provider("anthropic", self.anthropic_model))
            elif name == "bedrock":
                missing += [k for k, v in (("BEDROCK_MODEL", self.bedrock_model), ("BEDROCK_REGION", self.bedrock_region)) if not v]
                out.append(Provider("bedrock", self.bedrock_model, self.bedrock_region))
            elif name == "vertex":
                missing += [
                    k
                    for k, v in (
                        ("VERTEX_MODEL", self.vertex_model),
                        ("VERTEX_REGION", self.vertex_region),
                        ("VERTEX_PROJECT", self.vertex_project),
                    )
                    if not v
                ]
                out.append(Provider("vertex", self.vertex_model, self.vertex_region, self.vertex_project))
            else:
                missing.append(f"MODEL_PROVIDERS ({name!r} is not one of {', '.join(PROVIDERS)})")
        if not out and not missing:
            missing.append("MODEL_PROVIDERS")
        if missing:
            raise ConfigError("Model provider settings missing or invalid: " + ", ".join(missing))
        return out

    def missing_for_live(self, include_live_users: bool = True) -> list[str]:
        """Names of settings live execution needs that are unset, malformed or still
        the placeholder from .env.example.

        Values are never returned or printed, only the variable names. Pass
        include_live_users=False to check the accounts without asking for live runs.
        """
        problems = [] if _env("COMPOSIO_API_KEY") else ["COMPOSIO_API_KEY"]
        for name, value in {
            "SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID": self.sheets_employee_read_auth_config,
            "SHEETS_EMPLOYEE_WRITE_AUTH_CONFIG_ID": self.sheets_employee_write_auth_config,
            "SHEETS_READWRITE_AUTH_CONFIG_ID": self.sheets_readwrite_auth_config,
            "GITHUB_AUTH_CONFIG_ID": self.github_auth_config,
        }.items():
            if not _is_id(value, "ac_"):
                problems.append(f"{name} (expected an ac_... auth config ID)")
        for name, value in {
            "CONNECTION_A_ID": self.connection_a_read,
            "CONNECTION_B_ID": self.connection_b_read,
            "CONNECTION_A_WRITE_ID": self.connection_a_write,
            "CONNECTION_B_WRITE_ID": self.connection_b_write,
            "CONNECTION_ADMIN_ID": self.connection_hr_admin,
            "CONNECTION_TICKET_BOT_ID": self.connection_ticket_bot,
        }.items():
            if not _is_id(value, "ca_"):
                problems.append(f"{name} (expected a ca_... connected account ID)")
        if not self.master_sheet or self.master_sheet.startswith("dryrun-"):
            problems.append("SHEET_ADMIN_ID")
        for name, emp in (("SHEET_A_ID", self.employee_a), ("SHEET_B_ID", self.employee_b)):
            if emp not in self.record_sheets:
                problems.append(name)
        if self.tickets_repo in _PLACEHOLDER_REPOS or "/" not in self.tickets_repo:
            problems.append("GITHUB_TICKETS_REPO (expected owner/repo)")
        if include_live_users and not self.live_users:
            problems.append("LIVE_USERS")
        return problems

    @staticmethod
    def missing_for_slack(socket_mode: bool = True) -> list[str]:
        """Names of Slack settings that are unset or still placeholders, never values.
        Socket Mode needs an app token; HTTP events (AgentCore) need the signing secret."""
        def channel(name: str) -> bool:
            return re.fullmatch(r"[CG][A-Z0-9]+", _env(name)) is not None

        transport = (
            {"SLACK_APP_TOKEN (expected an xapp- app-level token)": _is_token(_env("SLACK_APP_TOKEN"), "xapp-")}
            if socket_mode
            else {"SLACK_SIGNING_SECRET": bool(_env("SLACK_SIGNING_SECRET"))}
        )
        checks = {
            "SLACK_BOT_TOKEN (expected an xoxb- bot token)": _is_token(_env("SLACK_BOT_TOKEN"), "xoxb-"),
            **transport,
            "SLACK_HELPDESK_CHANNEL (expected a C... channel ID, not a name)": channel("SLACK_HELPDESK_CHANNEL"),
            "SLACK_APPROVALS_CHANNEL (expected a C... channel ID, not a name)": channel("SLACK_APPROVALS_CHANNEL"),
            "SLACK_USER_MAP (expected U...:E... pairs, comma-separated)": _slack_user_map_ok(_env("SLACK_USER_MAP")),
        }
        return [name for name, ok in checks.items() if not ok]

    def require_live(self) -> None:
        """Fail fast, naming every missing setting, before any live call is attempted."""
        problems = self.missing_for_live()
        if problems:
            raise ConfigError(
                "Live execution needs these settings in .env (see .env.example): " + ", ".join(problems)
            )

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
