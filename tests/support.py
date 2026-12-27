"""Shared test helpers: a scripted model and request builders. No network, no model API."""

import json

from helpdesk.agent import Agent
from helpdesk.config import load_settings
from helpdesk.envelope import Envelope
from helpdesk.gateway import Gateway, Result
from helpdesk.llm import ChatResult
from helpdesk.roster import Roster
from helpdesk.store import Store

A, B, HR, IT = "E1010", "E1030", "E1005", "E1006"


def rows(store, query, params=()):
    """The rows of one query, as tuples."""
    return [tuple(r.values()) for r in store._run(query, params)]


def value(store, query, params=()):
    """The first column of the first row."""
    return rows(store, query, params)[0][0]


def make_world(db_url):
    """Dry-run settings, a store on the test database, the roster and a gateway."""
    s = load_settings(
        dry_run=True,
        record_sheets={A: "sheetA", B: "sheetB"},
        master_sheet="master",
        tickets_repo="acme/helpdesk",
        ticket_bot="ticket_bot",
        hr_approver=HR,
        it_approver=IT,
    )
    store = Store(db_url)
    ro = Roster()
    return s, store, ro, Gateway(s, store, ro)


class ScriptedModel:
    """Returns the given messages in order, one per agent model call, and records which
    tools each call offered. Classification calls answer out_of_scope, not sensitive (so
    the rules' category stands) unless classify=(category, sensitive) is given; taxonomy adds
    the domain, intent, execution_type and confidence to that answer."""

    def __init__(self, *messages, classify=None, taxonomy=None):
        self.messages = list(messages)
        self.classify = classify  # (category, sensitive) to answer classification calls with
        self.taxonomy = taxonomy or {}
        self.offered: list[list[str] | None] = []  # tools the model may call, per agent turn
        self.sent: list[list[str] | None] = []  # tool schemas sent, per agent turn
        self.usage = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0}
        self.wait_ms = 0

    def chat(self, msgs, format=None, tools=None, **kw):
        if format and "category" in format.get("properties", {}):
            cat, sens = self.classify or ("out_of_scope", False)
            answer = {"category": cat, "sensitive": sens, **self.taxonomy}
            return ChatResult({"content": json.dumps(answer)}, 1, 0, 0, True)
        if not format:
            names = [t["function"]["name"] for t in tools] if tools else None
            self.sent.append(names)
            self.offered.append(names if kw.get("allow_tools", True) else None)
        return ChatResult(self.messages.pop(0), 1, 0, 0, True)


def tool_call(name, **args):
    return {
        "role": "assistant",
        "content": "",
        "tool_calls": [{"function": {"name": name, "arguments": args}}],
    }


def say(text):
    return {"role": "assistant", "content": text}


def final(status, reply):
    return {"role": "assistant", "content": json.dumps({"status": status, "reply": reply})}


def mk(text, emp=A, rid="t1", received="2026-12-10T10:00:00-08:00"):
    ro = Roster()
    e = Envelope(rid, "test", "#ask-hr-it", emp, ro.get(emp)["slack_handle"], received, text)
    return ro.enrich(e)


def env_for(text, emp=A, rid="t1"):
    ro = Roster()
    return Envelope(rid, "test", "#c", emp, ro.get(emp)["slack_handle"], "2026-12-10T10:00:00-08:00", text)


def run(gw, llm, text, emp=A):
    gw.llm = llm
    env = env_for(text, emp)
    gw.store.save_request(env)
    opened = gw.open(env)
    return opened if isinstance(opened, Result) else Agent().run(opened)
