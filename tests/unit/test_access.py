"""Gateway access rules: identity x tool x target, auth config choice and identity mapping."""

from dataclasses import replace

import pytest
from support import A, B, HR, rows, value

from helpdesk.config import load_settings
from helpdesk.gateway import ISSUE, READ, WRITE, ComposioExecutor, Gateway, GatewayDenied
from helpdesk.roster import Roster


def test_employee_reads_only_own_sheet(env):
    s, store, ro, gw = env
    gw.call(acting_user=A, tool=READ, args={"spreadsheet_id": "sheetA", "range": "A1:Z2"}, request_id="t")
    for sheet in ("sheetB", "master"):
        with pytest.raises(GatewayDenied):
            gw.call(acting_user=A, tool=READ, args={"spreadsheet_id": sheet, "range": "A1"}, request_id="t")


def test_employee_writes_only_own_address_cell(env):
    s, store, ro, gw = env
    ok = {"spreadsheet_id": "sheetA", "range": "M2", "values": [["1 Main St"]], "value_input_option": "RAW"}
    gw.call(acting_user=A, tool=WRITE, args=ok, request_id="t")
    for bad in (
        {**ok, "range": "G2"},
        {**ok, "spreadsheet_id": "sheetB"},
        {**ok, "values": [["x", "y"]]},
        {**ok, "spreadsheet_id": "master"},
    ):
        with pytest.raises(GatewayDenied):
            gw.call(acting_user=A, tool=WRITE, args=bad, request_id="t")


def test_hr_can_read_all_but_not_write_master_without_approval(env):
    s, store, ro, gw = env
    for sheet in ("master", "sheetA", "sheetB"):
        gw.call(acting_user=HR, tool=READ, args={"spreadsheet_id": sheet, "range": "A1"}, request_id="t")
    with pytest.raises(GatewayDenied):
        gw.call(
            acting_user=HR,
            tool=WRITE,
            request_id="t",
            args={"spreadsheet_id": "master", "range": "H5", "values": [[HR]], "value_input_option": "RAW"},
        )


def test_ticket_bot_only_files_issues_in_configured_repo(env):
    s, store, ro, gw = env
    gw.call(
        acting_user="ticket_bot",
        tool=ISSUE,
        request_id="t",
        args={"owner": "acme", "repo": "helpdesk", "title": "[IT] Hardware fault: x"},
    )
    with pytest.raises(GatewayDenied):
        gw.call(
            acting_user="ticket_bot",
            tool=ISSUE,
            request_id="t",
            args={"owner": "evil", "repo": "helpdesk", "title": "[IT] Hardware fault: x"},
        )
    with pytest.raises(GatewayDenied):
        gw.call(acting_user="ticket_bot", tool=READ, request_id="t", args={"spreadsheet_id": "master"})


def test_unknown_tools_and_identities_denied(env):
    s, store, ro, gw = env
    with pytest.raises(GatewayDenied):
        gw.call(acting_user=A, tool="GOOGLESHEETS_DELETE_SHEET", args={}, request_id="t")
    with pytest.raises(GatewayDenied):
        gw.call(acting_user="E9999", tool=READ, args={"spreadsheet_id": "sheetA"}, request_id="t")
    denied = value(store, "SELECT COUNT(*) FROM tool_calls WHERE status='denied'")
    assert denied == 2


def test_connected_account_per_call():
    """Each call is pinned to one connection: employee reads to the read-only
    connection, only the write to the write connection, nothing for unknown users."""

    from helpdesk.config import load_settings
    from helpdesk.gateway import READ, WRITE

    s = replace(
        load_settings(),
        connection_a_read="ca_a_read",
        connection_a_write="ca_a_write",
        connection_hr_admin="ca_admin",
        connection_ticket_bot="ca_gh",
    )
    ex = object.__new__(ComposioExecutor)  # skip __init__: no Composio client needed
    ex.s = s
    emp = s.employee_a
    assert ex._connection(emp, "googlesheets", READ) == "ca_a_read"
    assert ex._connection(emp, "googlesheets", WRITE) == "ca_a_write"
    assert ex._connection(s.hr_approver, "googlesheets", READ) == "ca_admin"
    assert ex._connection(s.hr_approver, "googlesheets", WRITE) == "ca_admin"
    assert ex._connection(s.ticket_bot, "github", "GITHUB_CREATE_AN_ISSUE") == "ca_gh"
    assert ex._connection("E9999", "googlesheets", READ) == ""  # no pin, no call
    assert ex._connection(emp, "github", "GITHUB_CREATE_AN_ISSUE") == ""  # tickets only as ticket_bot


def test_replay_maps_every_sender_to_a_connected_test_account():
    s = load_settings(
        map_identities=True,
        employee_a=A,
        employee_b=B,
        hr_approver="E1005",
        it_approver="E1006",
        ticket_bot="ticket_bot",
    )
    ids = [r["employee_id"] for r in Roster().rows]
    accounts = {s.test_account_for(e, ids) for e in ids}
    assert accounts == {A, B, "E1005"}
    assert s.test_account_for(A, ids) == A and s.test_account_for("E1006", ids) == "E1005"
    assert s.test_account_for("ticket_bot", ids) == "ticket_bot"


def test_mapped_call_is_authorized_as_sender_and_logged_with_test_account(setup):
    s, store, ro, _ = setup

    s = replace(s, map_identities=True, employee_a=A, employee_b=B)
    gw = Gateway(s, store, ro)
    gw.call(
        acting_user="E1059",
        tool="GOOGLESHEETS_VALUES_GET",
        request_id="t",
        args={"spreadsheet_id": s.record_sheet_for("E1059"), "range": "A1:Z2"},
    )
    row = rows(store, "SELECT acting_user, composio_user FROM tool_calls")[0]
    assert row[0] == "E1059" and row[1] in (A, B)


def test_audit_log_never_stores_credentials(monkeypatch, env):
    from helpdesk.store import redact

    monkeypatch.setenv("COMPOSIO_API_KEY", "ak_supersecretvalue123")
    assert "supersecret" not in redact("HTTP 401 for key ak_supersecretvalue123")
    assert "[redacted]" in redact("Authorization: Bearer ya29.a0AfH6SMBexample")
    for plain in ("sheet 1AbC not shared", "risk-assessment pending", "a task-management tool"):
        assert redact(plain) == plain  # ordinary text untouched

    store = env[1]
    store.log_tool_call(
        request_id="r",
        approval_id=None,
        acting_user="E1010",
        tool="T",
        args={"note": "Bearer ya29.a0AfH6SMBexample", "api_key": "plain-looking-value"},
        mode="live",
        status="failed",
        error="denied: x-api-key=ak_supersecretvalue123",
    )
    store.event("x", actor="gateway", note="token xoxb-1234567890-abcdef")
    dump = str(rows(store, "SELECT t::text FROM audit.tool_calls t UNION ALL SELECT e::text FROM audit.events e"))
    assert "ya29" not in dump and "plain-looking" not in dump and "[redacted]" in dump
    assert "supersecret" not in dump and "xoxb-1234567890" not in dump


def test_a_call_whose_intent_cannot_be_recorded_never_runs(env, monkeypatch):
    _, store, _, gw = env
    ran = []
    monkeypatch.setattr(gw, "_log_only_result", lambda tool, args: ran.append(tool))

    def down(*_, **__):
        raise RuntimeError("audit log unavailable")

    monkeypatch.setattr(store, "event", down)
    with pytest.raises(RuntimeError, match="audit log unavailable"):
        gw.call(acting_user="E1010", tool=READ, args={"spreadsheet_id": "sheetA", "range": "A1:Z2"}, request_id="r")
    assert ran == []


def test_a_call_that_crashes_still_leaves_its_intent(env, monkeypatch):
    _, store, _, gw = env

    def crash(tool, args):
        raise RuntimeError("process died mid-call")

    monkeypatch.setattr(gw, "_log_only_result", crash)
    with pytest.raises(RuntimeError):
        gw.call(acting_user="E1010", tool=READ, args={"spreadsheet_id": "sheetA", "range": "A1:Z2"}, request_id="r")
    detail = value(store, "SELECT detail FROM audit.events WHERE event = 'tool_call_started'")
    assert detail["tool"] == READ and detail["args"]["spreadsheet_id"] == "sheetA"


def test_the_intent_leaves_out_the_value_being_written(env):
    _, store, _, gw = env
    args = {"spreadsheet_id": "sheetA", "range": "M2", "values": [["1 Main St"]], "value_input_option": "RAW"}
    gw.call(acting_user=A, tool=WRITE, args=args, request_id="r")
    detail = value(store, "SELECT detail FROM audit.events WHERE event = 'tool_call_started'")
    assert detail["args"]["range"] == "M2" and "1 Main St" not in str(detail)
