"""Gateway access layer: the only code path that runs a Composio tool.

Every call names the identity it acts as (a Composio user ID, which is the
Northwind employee ID or the ticket service user). The gateway decides, in code
and not in a prompt, whether that identity may make that call:

  employee     read own record sheet; write only the home_address cell of it
  HR approver  read any record, but not through the agent; write the master sheet only for a
               call that is listed in an approval that they themselves approved
  ticket_bot   create issues in the configured repo, nothing else; without an approval only the
               routine tickets below, and any other ticket (offboarding, privileged access)
               only as listed in an approval that was approved

Anything not listed is denied. Pay and bank tools are not listed at all
(policy 9). In log-only mode (DRY_RUN, or an identity not in LIVE_USERS), calls are
checked and logged but not sent to Composio; a placeholder result built from the
roster lets the request finish.
"""

from __future__ import annotations

import itertools
import logging
import re
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from ..config import Settings
from ..roster import COLUMNS, Roster
from ..store import Store

log = logging.getLogger(__name__)

READ = "GOOGLESHEETS_VALUES_GET"
WRITE = "GOOGLESHEETS_VALUES_UPDATE"
ISSUE = "GITHUB_CREATE_AN_ISSUE"

ADDRESS_COL = chr(ord("A") + COLUMNS.index("home_address"))  # "M"
RECORD_ROW = 2  # record sheets: header in row 1, the employee in row 2

TICKET_CATEGORIES = {  # the IT tickets the agent may open
    "hardware_fault": "Hardware fault",
    "accessory": "Accessory request",
    "standard_access": "Standard access request",
    "it_problem": "Persistent IT problem",
}
# Tickets that need no approval, by how their title starts. Code writes every title. A new kind
# of ticket is refused without an approval until it is added here.
ROUTINE_TICKETS = (
    *(f"[IT] {label}: " for label in TICKET_CATEGORIES.values()),
    "[People] Address change for ",
)


class GatewayDenied(Exception):
    pass


@dataclass
class ToolResult:
    ok: bool
    data: Any
    mode: str  # "dry" | "live"
    log_id: str | None = None
    error: str | None = None


class Executor(Protocol):
    def execute(self, acting_user: str, tool: str, args: dict) -> ToolResult: ...


def cell_range(col: str, row: int) -> str:
    return f"{col}{row}"


def master_row_for(roster: Roster, employee_id: str) -> int:
    """Row of an employee in the master sheet (loaded from employees.csv in order)."""
    for i, r in enumerate(roster.rows):
        if r["employee_id"] == employee_id:
            return i + 2
    raise KeyError(employee_id)


def _strip_sheet(rng: str) -> str:
    return rng.split("!", 1)[-1].replace("$", "").upper()


class Access:
    def __init__(self, settings: Settings, store: Store, roster: Roster, executor: Executor | None = None):
        self.s = settings
        self.store = store
        self.roster = roster
        self.executor = executor
        self._issue_no = itertools.count(1)
        self._roster_ids = [r["employee_id"] for r in roster.rows]

    # ---------------------------------------------------------------- policy
    def authorize(
        self, acting_user: str, tool: str, args: dict, approval_id: str | None, own_record_only: bool = False
    ) -> None:
        s = self.s
        sheet = args.get("spreadsheet_id", "")
        is_employee = acting_user in self.roster.by_id

        if acting_user == s.ticket_bot:
            if tool != ISSUE:
                raise GatewayDenied(f"{acting_user} may only create tickets")
            owner, repo = s.tickets_repo.split("/", 1)
            if args.get("owner", "").lower() != owner.lower() or args.get("repo", "").lower() != repo.lower():
                raise GatewayDenied("tickets may only go to " + s.tickets_repo)
            if approval_id or not args.get("title", "").startswith(ROUTINE_TICKETS):
                self._check_approved_call(acting_user, tool, args, approval_id)
            return

        if not is_employee:
            raise GatewayDenied(f"unknown identity {acting_user!r}")
        if not self.roster.is_active(acting_user):
            raise GatewayDenied(f"{acting_user} is not an active employee")

        if tool == READ:
            if sheet == s.record_sheet_for(acting_user):
                return
            # The agent never gets the Head of People's wider access, only their own record.
            if own_record_only:
                raise GatewayDenied(f"the agent may read only {acting_user}'s own record")
            if acting_user == s.hr_approver and (sheet == s.master_sheet or s.owner_of_record_sheet(sheet)):
                return  # policy 2: the People team can view every record
            raise GatewayDenied(f"{acting_user} may not read sheet {sheet}")

        if tool == WRITE:
            values = args.get("values")
            single_cell = isinstance(values, list) and len(values) == 1 and len(values[0]) == 1
            if not single_cell:
                raise GatewayDenied("writes must be a single cell")
            if sheet == s.record_sheet_for(acting_user):
                if _strip_sheet(args.get("range", "")) != cell_range(ADDRESS_COL, RECORD_ROW):
                    raise GatewayDenied("employees may change only their home address cell")
                return
            if sheet == s.master_sheet:
                self._check_approved_call(acting_user, tool, args, approval_id)
                return
            raise GatewayDenied(f"{acting_user} may not write sheet {sheet}")

        raise GatewayDenied(f"tool {tool} is not allowed for {acting_user}")

    def _check_approved_call(self, acting_user, tool, args, approval_id) -> None:
        if not approval_id:
            raise GatewayDenied("this ticket needs an approval" if tool == ISSUE else "master-sheet changes need an approval")
        a = self.store.get_approval(approval_id)
        if not a or a["status"] != "approved":
            raise GatewayDenied(f"approval {approval_id} is not approved")
        # Tickets are filed by the ticket service user, so only record changes are tied to the approver.
        if tool != ISSUE and a["decided_by"] != acting_user:
            raise GatewayDenied("approved changes run as the approver who approved them")
        planned = a["payload"].get("calls", [])
        if {"tool": tool, "args": args} not in planned:
            raise GatewayDenied("call does not match what was approved")

    # ------------------------------------------------------------------ call
    def call(
        self,
        *,
        acting_user: str,
        tool: str,
        args: dict,
        request_id: str | None,
        approval_id: str | None = None,
        own_record_only: bool = False,
    ) -> ToolResult:
        try:
            self.authorize(acting_user, tool, args, approval_id, own_record_only)
        except GatewayDenied as e:
            self.store.log_tool_call(
                request_id=request_id,
                approval_id=approval_id,
                acting_user=acting_user,
                tool=tool,
                args=args,
                mode="-",
                status="denied",
                error=str(e),
                composio_user="-",
            )
            self.store.event(
                "gateway_denied",
                actor=acting_user,
                request_id=request_id,
                approval_id=approval_id,
                tool=tool,
                reason=str(e),
            )
            raise

        # Authorization above uses the logical identity. Execution uses the Composio
        # user ID: the same identity, or its test account when replay maps identities.
        composio_user = (
            self.s.test_account_for(acting_user, self._roster_ids) if self.s.map_identities else acting_user
        )
        live = not self.s.dry_run and composio_user in self.s.live_users
        executor = self.executor if live else None
        # The intent goes on record first. If it can't be written, this raises and the
        # call never runs, so no action can happen without a trace. The value being written
        # (a home address, for example) is left out; the result row below has the full call.
        self.store.event(
            "tool_call_started",
            actor=acting_user,
            request_id=request_id,
            approval_id=approval_id,
            tool=tool,
            args={k: v for k, v in args.items() if k != "values"},
            composio_user=composio_user,
        )
        res = executor.execute(composio_user, tool, args) if executor else self._log_only_result(tool, args)
        self.store.log_tool_call(
            request_id=request_id,
            approval_id=approval_id,
            acting_user=acting_user,
            tool=tool,
            args=args,
            mode=res.mode,
            status="ok" if res.ok else "failed",
            log_id=res.log_id,
            error=res.error,
            composio_user=composio_user,
        )
        return res

    # -------------------------------------------------------------- dry run
    def _log_only_result(self, tool: str, args: dict) -> ToolResult:
        if tool == READ:
            sheet = args["spreadsheet_id"]
            owner = self.s.owner_of_record_sheet(sheet)
            rows = [self.roster.by_id[owner]] if owner in self.roster.by_id else self.roster.rows
            values = [COLUMNS] + [[r[c] for c in COLUMNS] for r in rows]
            m = re.fullmatch(r"A(\d+)", _strip_sheet(args.get("range", "")))
            if m:  # single employee_id cell
                i = int(m.group(1)) - 1
                values = [[values[i][0]]] if 0 <= i < len(values) else []
            return ToolResult(True, {"values": values}, "dry")
        if tool == WRITE:
            return ToolResult(True, {"updatedCells": 1, "updatedRange": args["range"]}, "dry")
        if tool == ISSUE:
            n = next(self._issue_no)
            return ToolResult(True, {"number": n, "html_url": f"dry-run://issues/{n}"}, "dry")
        return ToolResult(False, None, "dry", error="no log-only result for " + tool)


class ComposioExecutor:
    """Runs a tool through a Composio session for the acting user.

    Each session uses the direct tools preset with one toolkit and one tool, and is
    pinned to one connected account. The sandbox, Connect Links and proxy calls are
    off; a call to any other tool or toolkit is refused by Composio. Sessions are created on first use and reused
    for the life of the process, one per (identity, tool).
    """

    def __init__(self, settings: Settings):
        from composio import Composio  # imported lazily so dry-run needs no key

        self.s = settings
        self.c = Composio()
        self._sessions: dict[tuple[str, str], Any] = {}

    def _connection(self, acting_user: str, toolkit: str, tool: str) -> str:
        """The connected account a call runs on.

        Employees read through a connection whose OAuth scope is
        spreadsheets.readonly, so Google refuses a write made with it. Only the
        write tool uses the employee write connection; the gateway has already
        limited that call to the employee's own address cell. No fallback: a
        missing connection fails the call.
        """
        if toolkit == "github":
            purpose = "github"
        elif acting_user == self.s.hr_approver:
            purpose = "admin"
        else:
            purpose = "write" if tool == WRITE else "read"
        return self.s.connection_for(acting_user, purpose)

    def execute(self, acting_user: str, tool: str, args: dict) -> ToolResult:
        from composio import SESSION_PRESET_DIRECT_TOOLS
        from composio.exceptions import ComposioError as SdkError
        from composio_client import ComposioError as ApiError

        toolkit = tool.split("_", 1)[0].lower()
        connection = self._connection(acting_user, toolkit, tool)
        if not connection:
            return ToolResult(False, None, "live", error=f"no connected account configured for {acting_user} / {tool}")
        key = (acting_user, tool)
        try:
            if key not in self._sessions:
                self._sessions[key] = self.c.create(
                    user_id=acting_user,
                    session_preset=SESSION_PRESET_DIRECT_TOOLS,
                    toolkits={"enable": [toolkit]},
                    tools={toolkit: {"enable": [tool]}},
                    connected_accounts={toolkit: [connection]},
                    # Stated explicitly, not left to the preset: no sandbox (code
                    # execution), no Connect Links, no raw proxy calls.
                    sandbox={"enable": False},
                    manage_connections=False,
                    proxy_execute=False,
                )
            r = self._sessions[key].execute(tool, arguments=args)
        except (SdkError, ApiError, httpx.HTTPError) as e:
            # Session creation, auth, policy refusals and transport errors. The call is
            # recorded as failed; the caller decides what the requester is told.
            log.warning("composio %s as %s failed: %s", tool, acting_user, type(e).__name__)
            return ToolResult(False, None, "live", error=f"{type(e).__name__}: {e}"[:500])
        ok = r.result_type == "completed"
        if not ok:
            log.warning("composio %s as %s returned %s (log %s)", tool, acting_user, r.result_type, r.log_id)
        return ToolResult(
            ok, r.data, "live", log_id=r.log_id, error=None if ok else " ".join(str(r.error).split())[:500]
        )


def values_to_records(values: list[list[str]]) -> list[dict[str, str]]:
    if not values:
        return []
    header = values[0]
    return [dict(zip(header, row + [""] * (len(header) - len(row)), strict=False)) for row in values[1:]]
