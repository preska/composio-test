"""Fixtures shared by unit and integration tests.

Tests that keep state use a real PostgreSQL: a throwaway database, created and dropped by
each test run, on the compose.yaml server or the one TEST_DATABASE_ADMIN_URL names. They
connect as the application role, so its permissions are tested too.
"""

import os

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo
from support import make_world

from helpdesk import db
from helpdesk.store import Store

APP_ROLE = "helpdesk_test_app"
TABLES = (
    "helpdesk.requests, helpdesk.outcomes, helpdesk.approvals, helpdesk.agent_runs, helpdesk.deliveries,"
    " audit.tool_calls, audit.events, cache.llm_responses"
)


@pytest.fixture(scope="session")
def database():
    """(application URL, administrator URL) of this run's own database."""
    admin = os.environ.get("TEST_DATABASE_ADMIN_URL") or db.LOCAL_ADMIN_URL
    name = f"helpdesk_test_{os.getpid()}"
    url = make_conninfo(admin, user=APP_ROLE, password="test_only", dbname=name)
    try:
        db.init(admin, url)
    except psycopg.OperationalError:
        pytest.exit(f"The tests need PostgreSQL at {db.where(admin)}: docker compose up -d --wait", returncode=2)
    yield url, make_conninfo(admin, dbname=name)
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def db_url(database, monkeypatch):
    """The empty test database. Stores opened by the test are closed afterwards."""
    url, admin = database
    opened, init = [], Store.__init__

    def tracked(self, *args, **kw):
        init(self, *args, **kw)
        opened.append(self)

    monkeypatch.setattr(Store, "__init__", tracked)
    yield url
    for store in opened:
        store.close()
    with psycopg.connect(admin) as c:
        c.execute(f"TRUNCATE {TABLES}")


@pytest.fixture
def env(db_url):
    """(settings, store, roster, gateway) in dry run."""
    return make_world(db_url)


@pytest.fixture
def setup(db_url):
    """Same as env; the agent tests use this name."""
    return make_world(db_url)
