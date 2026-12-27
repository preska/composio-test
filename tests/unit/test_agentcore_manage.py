"""deploy/agentcore/manage.py: the command it runs inside the session, on a real database."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from support import env_for

from helpdesk.store import Store

MANAGE = Path(__file__).resolve().parents[2] / "deploy" / "agentcore" / "manage.py"


@pytest.fixture
def manage(monkeypatch):
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "botocore", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "botocore.config", SimpleNamespace(Config=dict))
    monkeypatch.setitem(
        sys.modules, "botocore.exceptions", SimpleNamespace(BotoCoreError=OSError, ClientError=OSError)
    )
    spec = importlib.util.spec_from_file_location("manage", MANAGE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_trail_defaults_to_the_latest_request(manage, db_url):
    store = Store(db_url)
    for rid in ("slack_2", "slack_1"):
        store.save_request(env_for("hello", rid=rid))
    path = f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}"
    env = {**os.environ, "DATABASE_URL": db_url, "DATABASE_AUTH": "password", "PATH": path}
    for request_id, shown, hidden in (("", "slack_1", "slack_2"), ("slack_2", "slack_2", "slack_1")):
        r = subprocess.run(["sh", "-c", manage.trail_command(request_id)], env=env, capture_output=True, text=True, check=False)
        assert shown in r.stdout and hidden not in r.stdout, r.stderr


def test_trail_accepts_only_a_request_id(manage):
    with pytest.raises(SystemExit):
        manage.trail_command("x; helpdesk approve apr_1 --as E1005")
