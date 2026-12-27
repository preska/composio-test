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
  updated at once, and again with the result. The agent loop that paused on the approval then
  resumes, and its reply goes to the requester by DM.

Classification
  With SHOW_CLASSIFICATION=1, the domain, intent, selected agent and confidence are posted
  under the reply; for a sensitive request, in the approvals channel instead.

Conversations
  When the helpdesk has answered or asked a question, the employee's reply in that thread
  continues the request: it is classified and routed again, with what they said before.
  Replies are ignored once a ticket is open or a person has the request, from anyone else,
  and when they only say thanks.

Duplicates
  Slack can deliver a message more than once. Each message is claimed in the database
  before anything is done for it, and a later delivery is dropped, even if the first
  one failed: it may already have changed a record.

Requests and button clicks are processed one at a time, under a lock, because one
Helpdesk object keeps running totals (model usage and waiting time) per request.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import UTC, datetime

from .. import approvals, panel
from ..config import load_settings
from ..envelope import Envelope
from ..pipeline import Helpdesk
from ..store import Store

log = logging.getLogger(__name__)

_THANKS = re.compile(
    r"\W*(?:(?:ok(?:ay)?|great|perfect|cool|awesome|got it|will do|that (?:worked|fixed it|helped)|it works(?: now)?|"
    r"thanks?(?: you)?(?: so much| a lot)?|thx|ty|cheers)\W*)+",
    re.IGNORECASE,
)


def parse_user_map(raw: str) -> dict[str, str]:
    """ "U01ABC:E1010,U02DEF:E1030" -> {"U01ABC": "E1010", "U02DEF": "E1030"}"""
    out = {}
    for pair in raw.split(","):
        if ":" in pair:
            slack_id, emp = pair.split(":", 1)
            out[slack_id.strip()] = emp.strip()
    return out


def approval_blocks(a: dict, requester_name: str, approver_label: str = "") -> list[dict]:
    payload = a["payload"]
    who = f"{approver_label} (`{a['approver_id']}`)," if approver_label else f"`{a['approver_id']}`"
    lines = [
        f"*{a['summary']}*",
        f"Requested by {requester_name} ({a['requested_by']}) · `{a['id']}`",
        f"Only {who} can approve or reject this. Other clicks are refused and logged.",
    ]
    lines += [f"• {n}" for n in payload.get("notes", [])]
    for c in payload.get("calls", []):
        args = {k: v for k, v in c["args"].items() if k != "body"}
        lines.append(f"On approve: `{c['tool']}` as `{c.get('acting_user', '?')}` `{json.dumps(args)}`")
    if not payload.get("calls"):
        lines.append("_On approve: nothing runs automatically; approving records that it was handled._")
    return [
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}},
        {
            "type": "actions",
            "block_id": "decision",
            "elements": [
                {
                    "type": "button",
                    "action_id": "approve",
                    "style": "primary",
                    "value": a["id"],
                    "text": {"type": "plain_text", "text": "Approve"},
                },
                {
                    "type": "button",
                    "action_id": "reject",
                    "style": "danger",
                    "value": a["id"],
                    "text": {"type": "plain_text", "text": "Reject"},
                },
            ],
        },
    ]


def build_app():
    from slack_bolt import App

    settings = load_settings()
    store = Store(settings.database_url, settings.database_auth)
    hd = Helpdesk(settings, store)
    user_map = parse_user_map(os.environ.get("SLACK_USER_MAP", ""))
    slack_of = {emp: uid for uid, emp in user_map.items()}
    helpdesk_channel = os.environ["SLACK_HELPDESK_CHANNEL"]
    approvals_channel = os.environ["SLACK_APPROVALS_CHANNEL"]
    lock = threading.RLock()
    app = App(token=os.environ["SLACK_BOT_TOKEN"])

    def approver_label(employee_id: str) -> str:
        role = "IT Manager" if employee_id == settings.it_approver else "Head of People"
        return f"{hd.roster.full_name(employee_id)}, the {role}"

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
        with lock:  # so a second quick reply sees what the first one led to
            receive(event, client)

    def receive(event, client) -> None:
        uid, ts, text = event.get("user"), event["ts"], event.get("text", "")
        emp_id = user_map.get(uid)
        thread, last_reply = event.get("thread_ts"), None
        if thread and thread != ts:
            so_far = store.open_conversation(f"slack_{thread.replace('.', '_')}", emp_id)
            if so_far is None or _THANKS.fullmatch(text):
                return
            text, last_reply = f"{so_far[0]}\n{text}", so_far[1]
        if not emp_id:
            client.chat_postMessage(
                channel=helpdesk_channel,
                thread_ts=ts,
                text="Your Slack account isn't linked to an employee record, so I can't act on this.",
            )
            return
        emp = hd.roster.get(emp_id) or {}
        env = Envelope(
            request_id=f"slack_{ts.replace('.', '_')}",
            source="slack",
            channel=helpdesk_channel,
            employee_id=emp_id,
            slack_handle=emp.get("slack_handle", ""),
            received_at=datetime.fromtimestamp(float(ts), UTC).astimezone().isoformat(timespec="seconds"),
            text=text,
            thread_ref=thread or ts,
            follow_up=last_reply is not None,
            last_reply=last_reply or "",
        )
        earlier = store.claim_delivery(env.request_id)
        if earlier:
            log.info("duplicate delivery of %s dropped", env.request_id)
            store.event("duplicate_dropped", actor="helpdesk", request_id=env.request_id, earlier=earlier)
            return
        try:
            process(env, client)
        except Exception:
            store.finish_delivery(env.request_id, "failed")
            raise
        store.finish_delivery(env.request_id, "done")

    def process(env: Envelope, client) -> None:
        emp_id, ts = env.employee_id, env.thread_ref
        with lock:
            o = hd.handle(env)
            items = store.list_approvals(None, request_id=env.request_id)
        if o.reply:
            if o.reply.visibility == "dm" and dm(client, emp_id, o.reply.text):
                client.chat_postMessage(
                    channel=helpdesk_channel, thread_ts=ts, text="I've sent you a direct message about this."
                )
            else:
                client.chat_postMessage(channel=helpdesk_channel, thread_ts=ts, text=o.reply.text)
        if settings.show_classification:
            # Sensitive requests: only where approvers can see it.
            private = o.route == "human_review"
            client.chat_postMessage(
                channel=approvals_channel if private else helpdesk_channel,
                text=f"How {env.request_id} was classified",
                blocks=panel.slack_blocks(o),
                **({} if private else {"thread_ts": ts}),
            )
        for a in items:
            client.chat_postMessage(
                channel=approvals_channel,
                text=a["summary"],
                blocks=approval_blocks(
                    a, hd.roster.full_name(a["requested_by"]), approver_label(a["approver_id"])
                ),
            )

    def show(client, body, text: str) -> None:
        """Replace an approval card with one line of text and no buttons."""
        client.chat_update(
            channel=body["channel"]["id"],
            ts=body["message"]["ts"],
            text=text,
            blocks=[{"type": "section", "text": {"type": "mrkdwn", "text": text}}],
        )

    def decide(ack, body, client, approve: bool):
        ack()
        clicker = body["user"]["id"]
        approval_id = body["actions"][0]["value"]
        actor = user_map.get(clicker, f"slack:{clicker}")
        verb = "Approved" if approve else "Rejected"
        waiting = store.get_approval(approval_id)
        if waiting and waiting["status"] == "pending" and waiting["approver_id"] == actor:
            # Applying a change can take several seconds, and other requests may be ahead of
            # it: take the buttons away at once. A refusal or an error below puts them back.
            show(client, body, f"*{waiting['summary']}*\n{verb} by <@{clicker}> ({actor}) · working on it…")
        with lock:
            current = store.get_approval(approval_id)
            if current and current["status"] != "pending":
                # Decided elsewhere (for example from the command line): show the
                # recorded decision instead of leaving stale buttons on the card.
                client.chat_update(
                    channel=body["channel"]["id"],
                    ts=body["message"]["ts"],
                    text=f"{current['status'].capitalize()}: {current['summary']}",
                    blocks=[
                        {
                            "type": "section",
                            "text": {
                                "type": "mrkdwn",
                                "text": f"*{current['summary']}*\n{current['status'].capitalize()} by "
                                f"{current['decided_by']} at {current['decided_at']}"
                                + (f" · reason: {current['reason']}" if current["reason"] else "")
                                + f" · `{approval_id}`",
                            },
                        }
                    ],
                )
                client.chat_postEphemeral(
                    channel=body["channel"]["id"],
                    user=clicker,
                    text=f"{approval_id} was already {current['status']} by "
                    f"{current['decided_by']}. Nothing was changed.",
                )
                return
            try:
                r = approvals.decide(
                    approval_id,
                    actor,
                    approve,
                    hd.gw,
                    store,
                    reason="" if approve else f"Rejected in Slack by {actor}",
                )
                outcome = r["status"]
            except approvals.ApprovalError as e:
                client.chat_postEphemeral(channel=body["channel"]["id"], user=clicker, text=f"Refused: {e}")
                # Record the refused click on the card itself, so everyone in the channel
                # sees why the card is still open. The buttons stay for the real approver.
                blocks = [b for b in body["message"]["blocks"] if b.get("block_id") != "refused"]
                note = (
                    f"{'Approve' if approve else 'Reject'} click by <@{clicker}> ({actor}) refused: {e}. "
                    f"Still waiting for the assigned approver."
                )
                blocks.insert(
                    len(blocks) - 1,
                    {
                        "type": "context",
                        "block_id": "refused",
                        "elements": [{"type": "mrkdwn", "text": note}],
                    },
                )
                client.chat_update(
                    channel=body["channel"]["id"],
                    ts=body["message"]["ts"],
                    text=body["message"].get("text", ""),
                    blocks=blocks,
                )
                return
            except Exception:
                client.chat_update(
                    channel=body["channel"]["id"],
                    ts=body["message"]["ts"],
                    text=body["message"].get("text", ""),
                    blocks=body["message"]["blocks"],
                )
                raise
            a = store.get_approval(approval_id)
        if a is None:  # deleted or reset since the card was posted
            log.warning("approval %s no longer exists; click ignored", approval_id)
            return
        show(client, body, f"*{a['summary']}*\n{verb} by <@{clicker}> ({actor}) · result: `{outcome}` · `{approval_id}`")
        with lock:
            reply = hd.resume(approval_id)
        dm(
            client,
            a["requested_by"],
            reply.text
            if reply
            else f'Your request "{a["summary"]}" was {verb.lower()} by the '
            f"{'IT Manager' if a['approver_id'] == settings.it_approver else 'Head of People'}."
            + ("" if outcome != "failed" else " Applying it failed; the People team has been notified."),
        )

    app.action("approve")(lambda ack, body, client: decide(ack, body, client, True))
    app.action("reject")(lambda ack, body, client: decide(ack, body, client, False))
    return app


def run() -> None:
    from slack_bolt.adapter.socket_mode import SocketModeHandler

    logging.basicConfig(level=logging.INFO)
    settings = load_settings()
    missing = settings.missing_for_slack()
    if missing:
        raise SystemExit(f"Missing or placeholder Slack settings in .env (see .env.example): {', '.join(missing)}")
    if not settings.dry_run:
        settings.require_live()
    from ..llm import Claude

    Claude(providers=settings.providers()).check()  # fail at startup, not on the first message
    SocketModeHandler(build_app(), os.environ["SLACK_APP_TOKEN"]).start()
