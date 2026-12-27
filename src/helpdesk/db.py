"""PostgreSQL connections, migrations and roles.

Three roles, so that no part of the running helpdesk is a database administrator:

  administrator     owns the tables; used only by `helpdesk db init` (DATABASE_ADMIN_URL)
  helpdesk_app      the running helpdesk (DATABASE_URL). Reads and writes its working
                    state; may add to the audit log but not change or delete it; no DDL
  helpdesk_auditor  read-only, no login; grant it to people who review the log

The model has no database access at all. It sees at most four gateway tools, and the gateway
code runs the fixed, parameterized statements in store.py.
"""

from __future__ import annotations

import json
import os
from importlib import resources

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from .config import ConfigError, load_settings

# The compose.yaml database, reachable from this machine only.
LOCAL_ADMIN_URL = "postgresql://postgres:postgres_local@127.0.0.1:5433/postgres"
AUDITOR = "helpdesk_auditor"
CONNECT_TIMEOUT_S = 5

# Defaults for every session of the application role. A stuck query or a forgotten
# transaction ends by itself instead of holding up an approval.
ROLE_SETTINGS = {
    "statement_timeout": "5s",
    "lock_timeout": "2s",
    "idle_in_transaction_session_timeout": "30s",
    "search_path": "helpdesk, audit, cache",
}


def migrations() -> list[tuple[str, str]]:
    """(version, SQL) in order, from migrations/NNNN_name.sql."""
    files = [f for f in resources.files(__package__).joinpath("migrations").iterdir() if f.name.endswith(".sql")]
    return sorted((f.name.split("_")[0], f.read_text()) for f in files)


def where(url: str) -> str:
    """host:port/database, safe to print."""
    d = conninfo_to_dict(url)
    return f"{d.get('host', 'localhost')}:{d.get('port', '5432')}/{d.get('dbname', '')}"


def connect_args(url: str, auth: str) -> dict:
    """Extra connection arguments. With IAM the password is a token that lasts 15 minutes
    and is checked only when connecting, so it is made afresh for every new connection."""
    args = {"connect_timeout": CONNECT_TIMEOUT_S, "application_name": "helpdesk"}
    if auth == "iam":
        import boto3

        d = conninfo_to_dict(url)
        args["password"] = boto3.client("rds").generate_db_auth_token(
            DBHostname=d["host"], Port=int(d.get("port", 5432)), DBUsername=d["user"]
        )
    return args


def check(url: str, auth: str = "password") -> None:
    """Raise ConfigError unless the database answers and has every migration."""
    try:
        with psycopg.connect(url, **connect_args(url, auth)) as c:
            ready = c.execute("SELECT to_regclass('helpdesk.schema_migrations')").fetchone()[0]
            done = {r[0] for r in c.execute("SELECT version FROM helpdesk.schema_migrations")} if ready else set()
    except psycopg.Error as e:
        raise ConfigError(
            f"PostgreSQL at {where(url)} did not accept the connection ({type(e).__name__}). For a local "
            "database: `docker compose up -d --wait`, then `python -m helpdesk db init`"
        ) from e
    if {v for v, _ in migrations()} - done:
        raise ConfigError(f"The database at {where(url)} is not up to date: run `python -m helpdesk db init`")


def _roles(c: psycopg.Connection, app: str, password: str | None, iam: bool) -> None:
    for role, login in ((app, "LOGIN"), (AUDITOR, "NOLOGIN")):
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
            c.execute(sql.SQL("CREATE ROLE {} " + login).format(sql.Identifier(role)))
    if iam:
        c.execute(sql.SQL("GRANT rds_iam TO {}").format(sql.Identifier(app)))
    elif password:
        c.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(app), sql.Literal(password)))
    for name, value in ROLE_SETTINGS.items():
        # search_path is a list; quoting it whole would name one schema.
        v = sql.SQL(value) if name == "search_path" else sql.Literal(value)
        c.execute(sql.SQL("ALTER ROLE {} SET {} = {}").format(sql.Identifier(app), sql.SQL(name), v))


def _grants(c: psycopg.Connection, dbname: str, app: str, scratch: bool) -> None:
    ids = {"db": sql.Identifier(dbname), "app": sql.Identifier(app), "auditor": sql.Identifier(AUDITOR)}
    statements = [
        "REVOKE ALL ON DATABASE {db} FROM PUBLIC",
        "GRANT CONNECT ON DATABASE {db} TO {app}, {auditor}",
        "GRANT USAGE ON SCHEMA helpdesk, audit, cache TO {app}",
        "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA helpdesk, cache TO {app}",
        "REVOKE INSERT, UPDATE ON helpdesk.schema_migrations FROM {app}",
        "GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA audit TO {app}",
        "GRANT USAGE ON SCHEMA helpdesk, audit TO {auditor}",
        "GRANT SELECT ON ALL TABLES IN SCHEMA helpdesk, audit TO {auditor}",
    ]
    if scratch:  # replays and the demo start from empty tables
        statements.append("GRANT TRUNCATE ON ALL TABLES IN SCHEMA helpdesk, audit, cache TO {app}")
        statements.append("REVOKE TRUNCATE ON helpdesk.schema_migrations FROM {app}")
    for s in statements:
        c.execute(sql.SQL(s).format(**ids))


def init(admin_url: str, app_url: str, *, iam: bool = False, scratch: bool = False) -> list[str]:
    """Create the database and roles if needed, apply new migrations and set the grants.
    Safe to repeat. Returns the versions applied."""
    target = conninfo_to_dict(app_url)
    dbname, app = target["dbname"], target["user"]
    with psycopg.connect(admin_url, autocommit=True, connect_timeout=CONNECT_TIMEOUT_S) as c:
        # Session-level, so two deployments can't create the same role or database at once.
        c.execute("SELECT pg_advisory_lock(hashtext('helpdesk.init'))")
        _roles(c, app, target.get("password"), iam)
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", (dbname,)).fetchone():
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
        applied = []
        with psycopg.connect(make_conninfo(admin_url, dbname=dbname), connect_timeout=CONNECT_TIMEOUT_S) as t:
            done = set()
            if t.execute("SELECT to_regclass('helpdesk.schema_migrations')").fetchone()[0]:
                done = {r[0] for r in t.execute("SELECT version FROM helpdesk.schema_migrations")}
            for version, script in migrations():
                if version in done:
                    continue
                t.execute(script)
                t.execute(
                    "CREATE TABLE IF NOT EXISTS helpdesk.schema_migrations"
                    " (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
                )
                t.execute("INSERT INTO helpdesk.schema_migrations (version) VALUES (%s)", (version,))
                applied.append(version)
            _grants(t, dbname, app, scratch)
    return applied


def init_local() -> None:
    """`helpdesk db init`: the main database, and the two that replays and the demo clear."""
    s = load_settings()
    admin = os.environ.get("DATABASE_ADMIN_URL", "").strip() or LOCAL_ADMIN_URL
    for url, scratch in ((s.database_url, False), (s.replay_database_url, True), (s.demo_database_url, True)):
        try:
            applied = init(admin, url, iam=s.database_auth == "iam", scratch=scratch)
        except psycopg.OperationalError as e:
            raise ConfigError(
                f"PostgreSQL at {where(admin)} did not accept the administrator's connection. Start it with "
                "`docker compose up -d --wait`, or set DATABASE_ADMIN_URL"
            ) from e
        print(f"{where(url)}: {'applied ' + ', '.join(applied) if applied else 'up to date'}")


def lambda_handler(_event, _context) -> dict:
    """The same for AWS, run by deploy.sh inside the VPC (MigrateFunction). Only this
    function can read the administrator's password, which RDS keeps and rotates."""
    import boto3

    arn = os.environ["DATABASE_ADMIN_SECRET_ARN"]
    admin = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"])
    s = load_settings()
    d = conninfo_to_dict(s.database_url)
    admin_url = make_conninfo(s.database_url, user=admin["username"], password=admin["password"], dbname="postgres")
    return {"database": f"{d['host']}/{d['dbname']}", "applied": init(admin_url, s.database_url, iam=True)}
