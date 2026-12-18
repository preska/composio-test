"""Slack adapter: Socket Mode listener, replies, and approval buttons.

Inbound
  A message in SLACK_HELPDESK_CHANNEL becomes an envelope. The sender's Slack user
  ID is mapped to an employee ID through SLACK_USER_MAP; that mapping is the only
  source of identity. Messages from unmapped users get a reply and are not
  processed.

Outbound
  * Replies marked "thread" are posted in the message's thread.
  * Replies marked "dm" are sent to the employee by direct message. The thread gets
    a short note with no personal details.
  * Each approval item created for the request is posted to SLACK_APPROVALS_CHANNEL
    with Approve and Reject buttons.

Approval buttons
  The clicker's Slack user ID is mapped to an employee ID and passed to
  approvals.decide(), which refuses anyone but the assigned approver. The card is
  updated with the decision, and the requester is told the outcome by DM.

Requests and button clicks are processed one at a time, under a lock, because
the pipeline shares one SQLite connection.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timezone

from .. import approvals
from ..config import load_settings
from ..envelope import Envelope
from ..pipeline import Helpdesk
from ..store import Store

def parse_user_map(raw: str) -> dict[str, str]:
    """"U01ABC:E1010,U02DEF:E1030" -> {"U01ABC": "E1010", "U02DEF": "E1030"}"""
    out = {}
    for pair in raw.split(","):
        if ":" in pair:
            slack_id, emp = pair.split(":", 1)
            out[slack_id.strip()] = emp.strip()
    return out


def approval_blocks(a: dict, requester_name: str) -> list[dict]:
    payload = json.loads(a["payload_json"]) if "payload_json" in a else a["payload"]
    lines = [f"*{a['summary']}*", f"Requested by {requester_name} ({a['requested_by']}) · "
                                  f"approver `{a['approver_id']}` · `{a['id']}`"]
    lines += [f"• {n}" for n in payload.get("notes", [])]
    for c in payload.get("calls", []):
        args = {k: v for k, v in c["args"].items() if k != "body"}
        lines.append(f"On approve: `{c['tool']}` as `{c.get('acting_user', '?')}` `{json.dumps(args)}`")
    if not payload.get("calls"):
        lines.append("_On approve: nothing runs automatically; approving records that it was handled._")
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {"type": "actions", "block_id": "decision", "elements": [
            {"type": "button", "action_id": "approve", "style": "primary", "value": a["id"],
             "text": {"type": "plain_text", "text": "Approve"}},
            {"type": "button", "action_id": "reject", "style": "danger", "value": a["id"],
             "text": {"type": "plain_text", "text": "Reject"}},
        ]},
    ]


def build_app():
    from slack_bolt import App

    settings = load_settings()
    store = Store(settings.db_path, check_same_thread=False)
    hd = Helpdesk(settings, store)
    user_map = parse_user_map(os.environ.get("SLACK_USER_MAP", ""))
    slack_of = {emp: uid for uid, emp in user_map.items()}
    helpdesk_channel = os.environ["SLACK_HELPDESK_CHANNEL"]
    approvals_channel = os.environ["SLACK_APPROVALS_CHANNEL"]
    lock = threading.Lock()
    app = App(token=os.environ["SLACK_BOT_TOKEN"])

    def dm(client, employee_id: str, text: str) -> bool:
        uid = slack_of.get(employee_id)
        if not uid:
            return False
        ch = client.conversations_open(users=uid)["channel"]["id"]
        client.chat_postMessage(channel=ch, text=text)
        return True

    @app.event("message")
    def on_message(event, client):
        if event.get("channel") != helpdesk_channel or event.get("subtype") or event.get("bot_id"):
            return
        if event.get("thread_ts") and event.get("thread_ts") != event.get("ts"):
            return  # replies inside threads are not new requests
        uid, ts, text = event.get("user"), event["ts"], event.get("text", "")
        emp_id = user_map.get(uid)
        if not emp_id:
            client.chat_postMessage(channel=helpdesk_channel, thread_ts=ts,
                                    text="Your Slack account isn't linked to an employee record, so I can't act on this.")
            return
        emp = hd.roster.get(emp_id) or {}
        env = Envelope(
            request_id=f"slack_{ts.replace('.', '_')}", source="slack", channel=helpdesk_channel,
            employee_id=emp_id, slack_handle=emp.get("slack_handle", ""),
            received_at=datetime.fromtimestamp(float(ts), timezone.utc).astimezone().isoformat(timespec="seconds"),
            text=text, thread_ref=ts)
        with lock:
            o = hd.handle(env)
            items = [a for a in store.list_approvals(None) if a["request_id"] == env.request_id]
        if o.reply:
            if o.reply.visibility == "dm" and dm(client, emp_id, o.reply.text):
                client.chat_postMessage(channel=helpdesk_channel, thread_ts=ts,
                                        text="I've sent you a direct message about this.")
            else:
                client.chat_postMessage(channel=helpdesk_channel, thread_ts=ts, text=o.reply.text)
        for a in items:
            client.chat_postMessage(channel=approvals_channel, text=a["summary"],
                                    blocks=approval_blocks(a, hd.roster.full_name(a["requested_by"])))

    def decide(ack, body, client, approve: bool):
        ack()
        clicker = body["user"]["id"]
        approval_id = body["actions"][0]["value"]
        actor = user_map.get(clicker, f"slack:{clicker}")
        with lock:
            current = store.get_approval(approval_id)
            if current and current["status"] != "pending":
                # Decided elsewhere (for example from the command line): show the
                # recorded decision instead of leaving stale buttons on the card.
                client.chat_update(
                    channel=body["channel"]["id"], ts=body["message"]["ts"],
                    text=f"{current['status'].capitalize()}: {current['summary']}",
                    blocks=[{"type": "section", "text": {"type": "mrkdwn", "text":
                             f"*{current['summary']}*\n{current['status'].capitalize()} by "
                             f"{current['decided_by']} at {current['decided_at']}"
                             + (f" · reason: {current['reason']}" if current["reason"] else "")
                             + f" · `{approval_id}`"}}])
                client.chat_postEphemeral(channel=body["channel"]["id"], user=clicker,
                                          text=f"{approval_id} was already {current['status']} by "
                                               f"{current['decided_by']}. Nothing was changed.")
                return
            try:
                r = approvals.decide(approval_id, actor, approve, hd.gw, store,
                                     reason="" if approve else f"Rejected in Slack by {actor}")
                outcome = r["status"]
            except approvals.ApprovalError as e:
                client.chat_postEphemeral(channel=body["channel"]["id"], user=clicker, text=f"Refused: {e}")
                return
            a = store.get_approval(approval_id)
        verb = "Approved" if approve else "Rejected"
        client.chat_update(
            channel=body["channel"]["id"], ts=body["message"]["ts"], text=f"{verb}: {a['summary']}",
            blocks=[{"type": "section", "text": {"type": "mrkdwn", "text":
                     f"*{a['summary']}*\n{verb} by <@{clicker}> ({actor}) · result: `{outcome}` · `{approval_id}`"}}])
        dm(client, a["requested_by"],
           f"Your request \"{a['summary']}\" was {verb.lower()} by the "
           f"{'IT Manager' if a['approver_id'] == settings.it_approver else 'Head of People'}."
           + ("" if outcome != "failed" else " Applying it failed; the People team has been notified."))

    app.action("approve")(lambda ack, body, client: decide(ack, body, client, True))
    app.action("reject")(lambda ack, body, client: decide(ack, body, client, False))
    return app


def run() -> None:
    from slack_bolt.adapter.socket_mode import SocketModeHandler

    logging.basicConfig(level=logging.INFO)
    for k in ("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN", "SLACK_HELPDESK_CHANNEL", "SLACK_APPROVALS_CHANNEL",
              "SLACK_USER_MAP"):
        if not os.environ.get(k):
            raise SystemExit(f"Missing {k} in .env (see .env.example)")
    SocketModeHandler(build_app(), os.environ["SLACK_APP_TOKEN"]).start()
