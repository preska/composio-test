"""Live-mode configuration: every missing setting is named, and no value is ever echoed."""

from dataclasses import replace

import pytest

from helpdesk.__main__ import main
from helpdesk.config import ConfigError, load_settings

COMPLETE = dict(
    dry_run=False,
    live_users=frozenset({"E1010"}),
    sheets_employee_read_auth_config="ac_read",
    sheets_employee_write_auth_config="ac_write",
    sheets_readwrite_auth_config="ac_admin",
    github_auth_config="ac_gh",
    master_sheet="master-id",
    record_sheets={"E1010": "sheet-a", "E1030": "sheet-b"},
    employee_a="E1010",
    employee_b="E1030",
    tickets_repo="acme/tickets",
    connection_a_read="ca_a_read",
    connection_b_read="ca_b_read",
    connection_a_write="ca_a_write",
    connection_b_write="ca_b_write",
    connection_hr_admin="ca_admin",
    connection_ticket_bot="ca_gh",
)


def test_complete_live_config_passes(monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "secret-value-123")
    replace(load_settings(), **COMPLETE).require_live()


def test_every_missing_setting_is_named_without_values(monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "")
    s = replace(
        load_settings(),
        **{
            **COMPLETE,
            "github_auth_config": "not-an-id",
            "record_sheets": {},
            "live_users": frozenset(),
            "tickets_repo": "example-org/helpdesk-tickets",
            "connection_b_write": "",
        },
    )
    with pytest.raises(ConfigError) as e:
        s.require_live()
    msg = str(e.value)
    for name in (
        "COMPOSIO_API_KEY",
        "GITHUB_AUTH_CONFIG_ID",
        "SHEET_A_ID",
        "SHEET_B_ID",
        "LIVE_USERS",
        "CONNECTION_B_WRITE_ID",
        "GITHUB_TICKETS_REPO",
    ):
        assert name in msg
    assert "not-an-id" not in msg


def test_dry_run_needs_no_live_settings(monkeypatch):
    monkeypatch.delenv("COMPOSIO_API_KEY", raising=False)
    assert load_settings(dry_run=True).dry_run  # nothing to validate, nothing raised


def test_cli_reports_config_errors_cleanly(monkeypatch, capsys):
    monkeypatch.setattr(
        "helpdesk.__main__.cmd_approvals",
        lambda args: (_ for _ in ()).throw(ConfigError("Live execution needs: COMPOSIO_API_KEY")),
    )
    assert main(["approvals"]) == 2
    assert "Configuration error" in capsys.readouterr().err


def test_model_providers_are_tried_in_the_configured_order(monkeypatch):
    import pytest

    from helpdesk.config import ConfigError, Settings

    s = Settings(model_providers=("bedrock", "anthropic"), bedrock_model="bedrock-id", bedrock_region="us-west-2")
    assert [(p.name, p.model) for p in s.providers()] == [("bedrock", "bedrock-id"), ("anthropic", s.anthropic_model)]
    with pytest.raises(ConfigError, match="VERTEX_MODEL"):
        Settings(model_providers=("vertex",)).providers()
