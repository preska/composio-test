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


def test_env_example_placeholders_count_as_missing(monkeypatch):
    """A fresh .env copied from .env.example must not look configured."""
    monkeypatch.setenv("COMPOSIO_API_KEY", "secret-value-123")
    s = replace(
        load_settings(),
        **{
            **COMPLETE,
            "sheets_employee_read_auth_config": "ac_...",
            "connection_a_read": "ca_",
            "tickets_repo": "owner/repo",
            "master_sheet": "",
        },
    )
    missing = " ".join(s.missing_for_live())
    for name in ("SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID", "CONNECTION_A_ID", "GITHUB_TICKETS_REPO", "SHEET_ADMIN_ID"):
        assert name in missing


def test_empty_master_sheet_falls_back_to_the_dry_run_placeholder(monkeypatch):
    """SHEET_ADMIN_ID= (empty, as in .env.example) must never make the master sheet ""."""
    import importlib

    from helpdesk import config

    monkeypatch.setenv("SHEET_ADMIN_ID", "")
    try:
        assert importlib.reload(config).Settings().master_sheet == "dryrun-master-sheet"
    finally:
        monkeypatch.undo()
        importlib.reload(config)


def test_live_users_can_be_left_out_of_the_account_check(monkeypatch):
    monkeypatch.setenv("COMPOSIO_API_KEY", "secret-value-123")
    s = replace(load_settings(), **{**COMPLETE, "live_users": frozenset()})
    assert s.missing_for_live(include_live_users=False) == []
    assert s.missing_for_live() == ["LIVE_USERS"]


SLACK_OK = {
    "SLACK_BOT_TOKEN": "xoxb-111-222-secretvalue",
    "SLACK_APP_TOKEN": "xapp-1-A1-secretvalue",
    "SLACK_HELPDESK_CHANNEL": "C0123ABC",
    "SLACK_APPROVALS_CHANNEL": "G0456DEF",
    "SLACK_USER_MAP": "U01AAA:E1010,U02BBB:E1030",
}


def test_slack_settings_are_checked_and_placeholders_rejected(monkeypatch):
    from helpdesk.config import Settings

    for k, v in SLACK_OK.items():
        monkeypatch.setenv(k, v)
    assert Settings.missing_for_slack() == []
    for k, v in {
        "SLACK_BOT_TOKEN": "xoxb-...",
        "SLACK_APP_TOKEN": "",
        "SLACK_HELPDESK_CHANNEL": "C...",
        "SLACK_USER_MAP": "U...:E1010",
    }.items():
        monkeypatch.setenv(k, v)
    assert [m.split()[0] for m in Settings.missing_for_slack()] == [
        "SLACK_BOT_TOKEN",
        "SLACK_APP_TOKEN",
        "SLACK_HELPDESK_CHANNEL",
        "SLACK_USER_MAP",
    ]


def test_env_source_tells_shell_from_dotenv(monkeypatch, tmp_path):
    from helpdesk import config

    (tmp_path / ".env").write_text("FROM_FILE=abc\nOVERRIDDEN=file-value\n")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("FROM_FILE", "abc")
    monkeypatch.setenv("OVERRIDDEN", "shell-value")
    monkeypatch.delenv("NOWHERE", raising=False)
    assert config.env_source("FROM_FILE") == ".env"
    assert config.env_source("OVERRIDDEN") == "shell"
    assert config.env_source("NOWHERE") == "unset"


def test_check_names_missing_settings_and_never_prints_values(monkeypatch, capsys):
    import helpdesk.__main__ as cli

    monkeypatch.setattr(cli, "env_source", lambda name: "shell")
    monkeypatch.setenv("COMPOSIO_API_KEY", "secret-value-123")
    monkeypatch.setenv("SLACK_BOT_TOKEN", "xoxb-111-222-secretvalue")
    monkeypatch.delenv("SLACK_APP_TOKEN", raising=False)
    s = replace(load_settings(), **{**COMPLETE, "dry_run": True, "live_users": frozenset(), "connection_b_write": ""})
    monkeypatch.setattr(cli, "load_settings", lambda: s)
    assert main(["check"]) == 1
    out = capsys.readouterr().out
    assert "CONNECTION_B_WRITE_ID" in out and "SLACK_APP_TOKEN" in out
    assert "LIVE_USERS" not in out.split("Mode")[0]  # live runs off is not a missing setting
    assert "overrides .env" in out
    assert "secret-value-123" not in out and "secretvalue" not in out


def test_connections_lists_ids_but_never_token_data(monkeypatch, capsys):
    from types import SimpleNamespace as NS

    account = NS(
        id="ca_abc123",
        toolkit=NS(slug="googlesheets"),
        auth_config=NS(id="ac_read1"),
        status="ACTIVE",
        data={"access_token": "ya29.secret-token"},
    )

    class FakeComposio:
        connected_accounts = NS(list=lambda user_ids: NS(items=[account]))

    monkeypatch.setattr("composio.Composio", FakeComposio)
    assert main(["connections", "E1010"]) == 0
    out = capsys.readouterr().out
    assert "ca_abc123" in out and "ac_read1" in out and "ACTIVE" in out
    assert "secret-token" not in out


def test_connect_links_the_right_auth_config_and_names_the_setting(monkeypatch, capsys):
    from types import SimpleNamespace as NS

    import helpdesk.__main__ as cli

    calls = []

    def link(user_id, auth_config_id):
        calls.append((user_id, auth_config_id))
        return NS(redirect_url="https://connect.example/abc", wait_for_connection=lambda timeout: NS(id="ca_new1", status="ACTIVE"))

    accounts = []

    class FakeComposio:
        connected_accounts = NS(link=link, list=lambda user_ids: NS(items=list(accounts)))

    monkeypatch.setattr("composio.Composio", FakeComposio)
    monkeypatch.setattr(cli, "load_settings", lambda: replace(load_settings(), **COMPLETE))
    assert main(["connect", "E1030", "--config", "write"]) == 0
    out = capsys.readouterr().out
    assert calls == [("E1030", "ac_write")]
    assert "https://connect.example/abc" in out and "CONNECTION_B_WRITE_ID=ca_new1" in out
    # an identity that doesn't use that config is refused before any link is made
    assert main(["connect", "E1010", "--config", "admin"]) == 2
    assert calls == [("E1030", "ac_write")]
    # an identity already connected on that config gets its existing ID, and no new link
    accounts.append(NS(id="ca_old9", auth_config=NS(id="ac_write"), status="ACTIVE"))
    assert main(["connect", "E1030", "--config", "write"]) == 0
    assert "CONNECTION_B_WRITE_ID=ca_old9" in capsys.readouterr().out
    assert calls == [("E1030", "ac_write")]


def test_connect_reports_an_expired_link_without_a_traceback(monkeypatch, capsys):
    from types import SimpleNamespace as NS

    from composio.exceptions import SDKError

    import helpdesk.__main__ as cli

    def expire(timeout):
        raise SDKError("Connection ca_x entered terminal state 'EXPIRED' before becoming active")

    class FakeComposio:
        connected_accounts = NS(
            link=lambda user_id, auth_config_id: NS(
                id="ca_x", redirect_url="https://connect.example/x", wait_for_connection=expire
            ),
            list=lambda user_ids: NS(items=[]),
            get=lambda nanoid: NS(status_reason="Authorization was denied at the provider"),
        )

    monkeypatch.setattr("composio.Composio", FakeComposio)
    monkeypatch.setattr(cli, "load_settings", lambda: replace(load_settings(), **COMPLETE))
    assert main(["connect", "E1030", "--config", "write"]) == 1
    err = capsys.readouterr().err
    assert "EXPIRED" in err and "helpdesk connect E1030 --config write" in err
    assert "Reason: Authorization was denied at the provider" in err


def test_http_events_need_the_signing_secret_instead_of_the_app_token(monkeypatch):
    from helpdesk.config import Settings

    for k, v in {**SLACK_OK, "SLACK_APP_TOKEN": "", "SLACK_SIGNING_SECRET": ""}.items():
        monkeypatch.setenv(k, v)
    assert Settings.missing_for_slack(socket_mode=False) == ["SLACK_SIGNING_SECRET"]
