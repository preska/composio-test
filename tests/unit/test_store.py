"""The PostgreSQL store: what the application role may do, and what survives a race."""

import threading

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from support import HR, env_for, mk, rows, value

from helpdesk import approvals, db
from helpdesk.config import ConfigError, load_settings
from helpdesk.store import Store, clean


def test_the_application_role_cannot_change_the_audit_log_or_the_schema(env):
    store = env[1]
    store.event("x", actor="gateway")
    for statement in (
        "UPDATE audit.events SET actor = 'someone else'",
        "DELETE FROM audit.events",
        "TRUNCATE audit.events",
        "DELETE FROM audit.tool_calls",
        "DELETE FROM helpdesk.requests",
        "UPDATE helpdesk.schema_migrations SET version = '9999'",
        "DROP TABLE audit.events",
        "CREATE TABLE helpdesk.x (id int)",
        "CREATE TABLE public.x (id int)",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            store._run(statement)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        store.reset()  # only the replay and demo databases can be cleared
    assert value(store, "SELECT count(*) FROM audit.events") == 1
    assert rows(store, "SELECT rolsuper, rolcreatedb, rolcreaterole, rolbypassrls FROM pg_roles WHERE rolname = current_user") == [
        (False, False, False, False)
    ]


def test_the_auditor_can_only_read(env, database):
    env[1].event("x", actor="gateway")
    with psycopg.connect(database[1]) as c:
        c.execute(f"SET ROLE {db.AUDITOR}")
        assert c.execute("SELECT count(*) FROM audit.events").fetchone()[0] == 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO audit.events (actor, event, detail) VALUES ('a', 'b', '{}')")


def test_every_session_has_time_limits(env):
    for name in ("statement_timeout", "lock_timeout", "idle_in_transaction_session_timeout"):
        assert value(env[1], f"SHOW {name}") == db.ROLE_SETTINGS[name]


def test_two_approvals_at_the_same_moment_run_the_calls_once(env):
    s, store, ro, gw = env
    e = mk("Please update Marcus Kim's title to Staff Engineer, promo approved", emp="E1026")
    aid, _, _ = approvals.intake(e, "title_change", gw, store)
    both_read = threading.Barrier(2)
    get = store.get_approval

    def read_then_wait(approval_id):
        a = get(approval_id)
        if a["status"] == "pending" and not both_read.broken:
            both_read.wait(timeout=5)  # both have seen "pending" before either decides
        return a

    store.get_approval = read_then_wait
    results = []

    def click():
        try:
            results.append(approvals.decide(aid, HR, True, gw, store)["status"])
        except approvals.ApprovalError as err:
            results.append(str(err))

    threads = [threading.Thread(target=click) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == sorted(["executed", f"{aid} was just decided"])
    assert value(store, "SELECT count(*) FROM audit.tool_calls WHERE tool = 'GOOGLESHEETS_VALUES_UPDATE'") == 1
    assert value(store, "SELECT count(*) FROM audit.events WHERE event = 'approval_approved'") == 1


def test_a_dropped_connection_is_replaced(env, database):
    store = env[1]
    with psycopg.connect(database[1], autocommit=True) as c:
        c.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = 'helpdesk_test_app'")
    store.event("after", actor="gateway")
    assert value(store, "SELECT count(*) FROM audit.events") == 1


def test_a_paused_conversation_comes_back_exactly_as_it_was(env):
    store = env[1]
    messages = [{"role": "assistant", "z": 1, "a": {"y": "é\u0000", "b": [1, 2.50]}}]
    store.save_run("apr_1", "r1", messages=messages, facts={}, screen={}, pending_tool=True)
    got = store.get_run("apr_1")
    assert got["messages"] == messages and list(got["messages"][0]) == ["role", "z", "a"]
    assert got["pending_tool"] is True


def test_text_postgres_cannot_hold_is_cleaned(env):
    store = env[1]
    store.save_request(env_for("hi\u0000 there"))
    store.event("x", actor="gateway", note="a\u0000b")
    assert store.get_request("t1").text == "hi there"
    assert clean({"n": [1, "a\u0000"], "access_token": "short"}) == {"n": [1, "a"], "access_token": "[redacted]"}


def test_init_is_repeatable_and_a_missing_migration_is_named(database, monkeypatch):
    url, admin = database
    assert db.init(admin, url) == []
    db.check(url)
    monkeypatch.setattr(db, "migrations", lambda: [("0001", ""), ("9999", "")])
    with pytest.raises(ConfigError, match="db init"):
        db.check(url)


def test_an_unreachable_database_is_reported_without_the_password():
    url = "postgresql://helpdesk_app:hunter2secret@127.0.0.1:1/helpdesk"
    with pytest.raises(ConfigError) as e:
        Store(url)
    assert "127.0.0.1:1/helpdesk" in str(e.value) and "hunter2secret" not in str(e.value)
    assert "hunter2secret" not in repr(load_settings(database_url=url))


def test_replays_and_the_demo_use_their_own_databases():
    s = load_settings(database_url="postgresql://u:p@h:5/helpdesk?sslmode=require")
    assert db.where(s.replay_database_url) == "h:5/helpdesk_replay"
    assert db.where(s.demo_database_url) == "h:5/helpdesk_demo"
    assert "sslmode=require" in s.replay_database_url


def test_a_scratch_database_can_be_cleared(database):
    url, admin = database
    scratch = make_conninfo(url, dbname="helpdesk_test_scratch")
    db.init(admin, scratch, scratch=True)
    try:
        store = Store(scratch)
        store.cache_put("k", {"a": 1}, 5)
        store.save_request(env_for("hello"))
        store.reset()
        assert store.latest_request_id() is None and store.cache_get("k") == ({"a": 1}, 5)
        store.close()
    finally:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute("DROP DATABASE helpdesk_test_scratch WITH (FORCE)")


def test_iam_sign_in_makes_a_fresh_token_for_every_connection(monkeypatch):
    import sys
    from types import SimpleNamespace

    asked = []

    def token(**kw):
        asked.append(kw)
        return f"token-{len(asked)}"

    monkeypatch.setitem(
        sys.modules, "boto3", SimpleNamespace(client=lambda name: SimpleNamespace(generate_db_auth_token=token))
    )
    url = "postgresql://helpdesk_app@db.example:5432/helpdesk"
    assert [db.connect_args(url, "iam")["password"] for _ in range(2)] == ["token-1", "token-2"]
    assert asked[0] == {"DBHostname": "db.example", "Port": 5432, "DBUsername": "helpdesk_app"}


def test_the_audit_log_masks_personal_details_but_keeps_sheet_ids(env):
    _, store, _, _ = env
    street, email, phone, account = "7 Test Street, Austin TX 78701", "ana@example.com", "512-555-0142", "123456789012"
    sheet = "1AbC-12345678-xyz"  # a run of digits that would otherwise look like an account number
    store.log_tool_call(
        request_id="r",
        approval_id=None,
        acting_user="E1010",
        tool="T",
        args={"spreadsheet_id": sheet, "values": [[street]], "note": {"email": email}},
        mode="live",
        status="failed",
        error=f"could not reach {phone}",
    )
    store.event("x", actor="gateway", raw=f"send it to {street}", notes=[account])
    aid = store.create_approval(
        request_id="r", kind="review", approver_id=HR, requested_by="E1010", subject_id=None, summary="s", payload={}
    )
    assert store.decide_approval(aid, status="rejected", actor=HR, reason=f"call {phone}")

    dump = str(rows(store, "SELECT t::text FROM audit.tool_calls t UNION ALL SELECT e::text FROM audit.events e"))
    assert not [d for d in ("7 Test Street", email, phone, account) if d in dump]
    assert dump.count("[street address]") == 2 and dump.count("[phone number]") == 2
    assert "[email]" in dump and "[account number]" in dump and sheet in dump
