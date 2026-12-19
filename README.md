# Northwind HR and IT helpdesk

A Slack helpdesk built on [Composio](https://docs.composio.dev) sessions. Each request gets one
route, chosen in code: a fixed workflow, an agent, or human review. Every tool call executes in
a Composio session for the employee who asked (`user_id` = employee ID), on that employee's own
connected account. Sensitive changes run only after the HR admin approves, as the approver.

## Contents

1. [Setup and run](#setup-and-run): setup steps, `.env.example`, commands to run the bot and
   replay the samples
2. [Results](#results): the sample run, with a report and logs you can reproduce
3. [Architecture](#architecture): diagram, failure cases, main decisions, known limits
4. [Security review](#security-review): the one-page note in [`SECURITY.md`](SECURITY.md)
5. [Rollout plan](#rollout-plan)

[How AI tools were used](#how-ai-tools-were-used)

## Setup and run

Requirements: Python 3.12 and [Ollama](https://ollama.com). For live runs: a Composio project
and project API key, three Google accounts (Employee A, Employee B, HR admin), a Google Cloud
project, a GitHub repository for tickets, and a Slack workspace.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
ollama pull qwen3:8b && ollama create qwen3-8b-32k -f Modelfile
cp .env.example .env          # every setting is commented
```

A replay needs nothing else. For live runs:

1. **Composio.** Set the project API key as `COMPOSIO_API_KEY` in `.env`.
2. **Google OAuth app.** In Google Cloud, enable the Sheets API. Set the consent screen to
   External, in **Testing**, with your test accounts as test users and only the
   `https://www.googleapis.com/auth/spreadsheets.readonly` scope. Create a Web client with the
   redirect URI `https://backend.composio.dev/api/v3/toolkits/auth/callback`.
3. **Auth configs** (Composio dashboard → Auth Configs). Put each `ac_...` ID in `.env`:
   - `googlesheets-employee-read`: custom auth config. OAuth2, **Use your own developer
     credentials** (the Google OAuth app above), only `spreadsheets.readonly` (remove any
     default scopes the form adds);
   - `googlesheets-employee-write` and `googlesheets-hr-admin`: Composio managed auth, default
     scopes;
   - `github-tickets`: `github` toolkit, `repo` scope.
4. **Sheets** (in the HR admin's Google account). Import `sample-data/employees.csv` as the
   master sheet, keeping its row order. Create one record sheet per test employee (header row,
   their row in row 2), shared only with them as Editor. Put the sheet IDs in `.env`.
5. **Connected accounts.** For each Composio user, create a session and a Connect Link, and have
   that person complete the hosted OAuth flow (links expire after about 10 minutes):
   ```bash
   curl -s -X POST https://backend.composio.dev/api/v3.1/tool_router/session \
     -H "x-api-key: $COMPOSIO_API_KEY" -H "Content-Type: application/json" \
     -d '{"user_id":"E1010","toolkits":{"enable":["googlesheets"]},"auth_configs":{"googlesheets":"ac_..."}}'
   curl -s -X POST https://backend.composio.dev/api/v3.1/tool_router/session/<session_id>/link \
     -H "x-api-key: $COMPOSIO_API_KEY" -H "Content-Type: application/json" -d '{"toolkit":"googlesheets"}'
   ```
   Connect `E1010` and `E1030` once with each employee auth config, `E1005` with the HR admin
   auth config, and `ticket_bot` with the GitHub auth config (`"toolkit":"github"`). Put the
   employees' read connected account IDs (`ca_...`) in `.env` as `CONNECTION_A_ID` and
   `CONNECTION_B_ID`.
6. **Check isolation:** `.venv/bin/python scripts/isolation_check.py`.
7. **Slack.** Create the app from [`slack-manifest.yaml`](slack-manifest.yaml) (Socket Mode, no
   public URL). Install it, and create an app-level token with `connections:write`. Create
   `#ask-hr-it` and a private `#hr-approvals`, and invite `@helpdesk` to both. Fill in the Slack
   section of `.env`; `SLACK_USER_MAP` maps Slack member IDs to employee IDs.

Live mode checks its settings at startup and names any that are missing, without printing
values.

### Run the bot and replay the samples

```bash
# The bot. A call executes live only if DRY_RUN=0 and its user_id is in LIVE_USERS.
DRY_RUN=0 LIVE_USERS=E1010,E1030,E1005,ticket_bot .venv/bin/python -m helpdesk slack

# Replay the 100 sample requests in dry run (changes are logged, not made), then report.
.venv/bin/python -m helpdesk replay --save
.venv/bin/python -m helpdesk report                       # writes reports/results.md

# Held-out set.
.venv/bin/python -m helpdesk replay --file sample-data/holdout.jsonl --save
.venv/bin/python -m helpdesk report --from data/holdout_latest.json --out reports/holdout.md

.venv/bin/pytest                                          # 48 tests, no network needed
```

The replay maps each of the 47 sample senders to one of the Composio users with connected
accounts, as the brief allows; calls are still authorized as the real sender. Model responses
are cached in SQLite, so a second replay reproduces the first; `--no-cache` measures fresh.
`--rules-only` runs without Ollama.

| Command (`.venv/bin/python -m helpdesk ...`) | What it does |
|---|---|
| `ask --as E1010 "<message>" [--live]` | One message as an employee; prints route, tool calls and reply |
| `demo` | One request per route, plus the agent's failure cases |
| `approvals [--all]` | Approval items and the calls each would run |
| `approve <id> --as <employee_id>` / `reject <id> --as <employee_id> --reason "…"` | Decide an item; prints the requester's reply |
| `trail <request_id> [--replay]` | The full audit record for a request; `--replay` reads the latest replay (for example `trail req_006 --replay`) |
| `revoke <employee_id> [--yes]` | List an employee's Composio connected accounts; delete them with `--yes` |

The replay uses `data/replay.db`; the bot uses `data/helpdesk.db` (both owner-only).

## Results

The replay of all 100 sample requests, in dry run. Reproduce with the commands above.
Sources: [`reports/results.md`](reports/results.md) (full report and arithmetic),
[`reports/replay.log`](reports/replay.log) (console log) and
[`evidence/replay_20261219T230204Z.json`](evidence/replay_20261219T230204Z.json) (raw run).

| Measure | Result |
|---|---|
| Requests per route | Agent 44 · human review 43 · workflow 13 |
| Route accuracy | Labelled 30/30 · held-out 39/40 |
| Sensitive requests that skipped review | 0 |
| Latency p50 / p95 | All 1.3 / 6.8 s · agent 5.3 / 6.9 s · review and workflow about 1.1 / 1.3 s |
| Tokens per request | Agent 3,227 · review and workflow about 500 (classification only) |
| API cost | $0 (local model; Composio calls simulated) |

**Compared with sending every request to the agent (estimate, Claude Haiku 5.5 list prices: $0.10
per million input tokens, $0.50 per million output tokens)**

| 100 requests | Tokens in / out | Calculation | Cost |
|---|---:|---|---:|
| This design | 162,648 / 7,330 | (162,648 × 0.10 + 7,330 × 0.50) ÷ 1M | $0.0199 |
| All to the agent | 265,916 / 7,482 | 100 × (2,659 × 0.10 + 75 × 0.50) ÷ 1M | $0.0303 |

That is about 39% fewer tokens. Treat these as an order of magnitude: the counts come from the
local model's tokenizer, and prompt caching is ignored. The bigger difference is risk: sending
everything to the agent puts 43 sensitive requests in front of a model holding tools.

**Caveats**
- **30/30 is optimistic.** The keyword rules were written after reading the samples. The
  held-out set was written by a separate agent that never saw them
  ([`reports/holdout.md`](reports/holdout.md)). Its one route error sent a harmless question to
  review. One category (questions about the sender's own record) was added after the first
  held-out run, to fix a live failure; the held-out score moved from 38/40 to 39/40 as a side
  effect.
- **Agent answers.** 6 of 44 answers claimed a ticket or hand-off that didn't happen. They were
  blocked and sent to the People team. Three wrong answers passed the check: `req_096` and
  `hold_016` declined payroll questions, and `req_092` didn't open an access ticket.

## Architecture

![Solution architecture: an employee asks in Slack (1); the gateway identifies them, classifies the request and picks one route in code (2); the address workflow, the agent loop or human review runs (3); every tool call executes through Composio as the acting user, which calls Google Sheets or GitHub with the injected OAuth token (4); the reply goes back to Slack (5). In the agent loop the model asks for a tool, the gateway checks it, Composio executes it and the result returns to the model. Approvals go to the named approver in Slack asynchronously. Every step is written to the SQLite audit log.](architecture.svg)

1. **Ask:** an employee posts in `#ask-hr-it` (the bot doesn't take DMs), and the adapter maps
   them to an employee ID.
2. **Route:** the gateway checks the roster, classifies the message (keyword rules plus a local
   model) and picks a route in code.
3. **Run:** the workflow, the agent loop or human review.
4. **Execute:** each tool call is checked by the gateway, then runs through Composio in a
   session for the acting `user_id`, with one tool enabled. Composio injects that user's token
   server-side; tokens never reach our code. In the agent loop, the result goes back to the
   model.
5. **Reply and record:** DM for personal data. Every step goes to the SQLite audit log
   (`helpdesk trail <request_id>`).

Code: `helpdesk/gateway/` holds every rule (`policy.py`, `access.py`, `checks.py`), the Composio
executor and the agent's tools. `agent.py` holds only the prompt and the loop. The diagram is
drawn by `scripts/draw_architecture.py`.

### Routing

| Classification | Route |
|---|---|
| Sensitive (by either classifier), or sender unverified | `human_review` |
| Both classifiers say `address_change` | `workflow:address_change` |
| Anything else, including disagreement | `agent` (can't write records) |

No confidence score: a small model's scores aren't calibrated. Agreement between the two
classifiers is the signal instead. When they disagree, the request goes to the agent route,
which can't write records, so a misroute costs a weaker answer, not a wrong change.

### Identity

Composio `user_id` = employee ID. Each employee has a read-only Sheets connection (our own OAuth
app, `spreadsheets.readonly`) and a write connection used only by the workflow. Approved changes
run as the HR admin (`E1005`); tickets run as `ticket_bot`.

| Layer | Stops |
|---|---|
| Gateway rules (`access.py`) | Any record except the requester's own; any write except their address cell |
| Composio session | Any tool not enabled; B's connected account in A's session |
| OAuth scope | Writes with the read-only token |
| Google sharing | A's token reading B's sheet (403) |

Live check: 10/10 passed ([`evidence/isolation_20261219T231621Z.txt`](evidence/isolation_20261219T231621Z.txt)).

### Fixed workflow: home address change

No model. As the employee: `GOOGLESHEETS_VALUES_GET` (checks the row is theirs), then
`GOOGLESHEETS_VALUES_UPDATE` on the address cell only. Then `GITHUB_CREATE_AN_ISSUE` as
`ticket_bot`, without the address, and a DM to the employee.

### Agent

| Tool | Composio tool | Runs as | Limit |
|---|---|---|---|
| `get_record` | `GOOGLESHEETS_VALUES_GET` | Requester (read-only) | One allowed field of their own record; 3 per request |
| `open_it_ticket` | `GITHUB_CREATE_AN_ISSUE` | `ticket_bot` | Code writes the text; 1 per request |
| `hand_off_to_people_team` | None (review item) | | 1 per request |

These limits are enforced in code, outside the prompt:
- tools and budgets are set per session;
- `user_id` and arguments are set by code;
- after 4 model turns, tools are no longer offered;
- the answer must be JSON `{status, reply}`, and is rejected if it claims an action that didn't
  happen or cites figures not in its sources.

The only prompt-level control is quoting the message as data. Run `python -m helpdesk demo` to
see a hand-off and a refused cross-employee read.

### Approvals

Changes to manager, title, pay, bank or leave, offboarding, and privileged access each go to one
named approver: the Head of People, or the IT Manager for privileged access.
- Approve runs exactly the listed calls, as the approver. Reject runs nothing.
- Pay and bank changes are never automated.
- Clicks from anyone else are refused and logged.
- After the decision, the agent tells the requester.
- The audit log records who asked, who decided and what ran.

### Failure cases

| Failure | What happens |
|---|---|
| Sender not in the roster, or inactive | Human review; nothing runs |
| The two classifiers disagree | Agent route, which can't write records |
| Local model unreachable | Rules alone decide, so nothing reaches the workflow; agent requests are handed to the People team with a fixed reply |
| Agent asks for a tool it doesn't have, another employee's record, or over budget | Refused by the gateway, logged, and returned to the model as an error; Composio is never called |
| Agent can't answer | It hands off to the People team instead of guessing |
| Agent claims a ticket or hand-off that didn't happen | Answer rejected and not sent; the question goes to the People team |
| Agent hits 4 model turns | Tools are withdrawn; it must answer or hand off |
| Workflow read or write fails (Composio or Google error) | Human review, with the error in the audit log |
| Ticket creation fails | The employee is told; the address change stands |
| Someone other than the named approver clicks | Refused, noted on the card, logged |
| Process restarts while waiting for approval | The paused run is in SQLite and resumes on the decision |
| An approved call fails | Logged; the requester is told the People team has it; no retry or rollback |

### Main decisions

| Decision | Why | Trade-off |
|---|---|---|
| Route in code, before any model | Sensitive changes never depend on model behaviour | Two classifiers on every request |
| Two classifiers, no confidence score | Disagreement signals ambiguity; either can escalate | Some harmless questions go to review |
| One gateway in front of everything | All rules in one tested place; nothing to bypass | One component to harden |
| One Composio session per user and tool | Composio enforces tool allowlist and account ownership too | A session per call |
| Read-only OAuth for employee reads | Google itself refuses writes | Separate write connection to manage |
| Local model | No message text leaves the host | Weaker; result checks compensate |

### Known limits

This is a prototype, so the test-only parts (CSV roster, static Slack mapping, public ticket
repository, no failover) are out of scope here. These are the limits that would still matter
in a real deployment:

- **The result check catches false claims, not bad advice.** It blocks answers that claim an
  action that didn't happen or cite figures with no source. Answers that are wrong but
  consistent get through: `req_096` turned away a payroll question it should have handed to the
  People team.
- **The two classifiers aren't independent.** Both read the same text, so a message written to
  fool both can reach the workflow. What limits the damage is the gateway: the workflow can
  only write the sender's own address cell.
- **The model's category can flip on trivial wording changes.** A stray quotation mark once
  turned a start-date question into a "pay change". A model-only flag can send a request to
  review, never past it, and the reply to the employee stays neutral unless the keyword rules
  found the same category.
- **Prompt injection is limited, not prevented.** Quoting the message as data is the only
  prompt-level defence. An injected instruction can still steer the agent's wording and its
  choice of tools within budget (at most one ticket, reads of the sender's own record only).
- **The approver's connection is the most powerful credential.** Approved changes run on the HR
  admin's connected account, which has Composio's default Sheets scopes. Only the gateway rules
  and the one-tool session stand between a bug and that account's full access.
- **Approvals are safe to decide only in a single process.** The pending-status check and the
  update that executes the approval are separate steps, serialised by an in-process lock. Two
  instances could run the same approval twice; the fix is a conditional update
  (`WHERE status='pending'`).
- **No rollback.** If an approved write fails, someone has to follow up by hand.
- **The replay doesn't measure live latency.** Composio and provider calls are simulated, and a
  live call also creates a Composio session each time, so the replay latency is a lower bound.
- **The labelled sets are small and synthetic.** 30 labelled requests, plus a held-out set
  written by an AI agent rather than taken from real traffic. A fresh, uncached run reproduced
  every route and answer here; results on other hardware may differ.
- **Slack hasn't been re-tested live since routing moved into the gateway.** Every route and the
  approval flow were run live from the command line on the same code path
  ([`evidence/live_cli_20261219T2250Z.txt`](evidence/live_cli_20261219T2250Z.txt)); the Slack
  click path is tested only against a fake Slack client.
- **The approval card shows the roster's current value, not the sheet's.** The write itself
  re-reads the sheet row first.

### Assumptions

- Employees change their own address without approval; manager, title, pay and status changes
  need it.
- Record sheets: header in row 1, employee in row 2, address in column M (checked).
- The People team updates payroll and benefits from the address ticket.
- Approvers may approve their own requests, except changes to their own record.

## Security review

[`SECURITY.md`](SECURITY.md) is the one-page note for Northwind's security review. It covers
whose identity each action runs as, where tokens are kept, what the agent can and can't do, what
needs approval, what gets logged, and how access ends when an employee leaves. It closes with
the questions to ask Northwind before a rollout.

## Rollout plan

1. **Before a pilot.** Get answers to the questions in `SECURITY.md`. Replace the test parts:
   - the roster CSV with the HR system;
   - `SLACK_USER_MAP` with the identity provider;
   - the public GitHub repository with Northwind's ticketing system.

   Also: move the Google OAuth app to production, narrow the write scopes, add the IT
   Manager's account and a backup approver, and send the audit log to central storage.
2. **Shadow mode, about two weeks.** Run on real `#ask-hr-it` traffic with `DRY_RUN=1`: the bot
   logs what it would do and the People team answers as today. Compare its routes with what the
   team did, label the misses, and add them to the held-out set.
3. **Pilot with one team.** Turn on live calls only for pilot users (`LIVE_USERS`). Review
   hand-offs and rejected agent answers daily. Test offboarding end to end with `revoke`.
4. **Expand by department** while these hold: no sensitive request outside review, route
   accuracy at least the held-out figure, and a falling rate of rejected agent answers.

To roll back at any stage, set `DRY_RUN=1` or remove users from `LIVE_USERS`: calls go back to
being logged only, with no redeploy.

## How AI tools were used

The working model was human-led, AI-executed, human-verified, with Claude Code as the AI.

- **Human-led.** I set the scope, the architecture and the security decisions. For example, the
  agent is only a loop, and one gateway holds the model, tools and rules. Approvals pause the
  loop and resume it after the decision. Employee reads use a read-only OAuth app. I also set up
  the Google, Composio, GitHub and Slack accounts and connected them.
- **AI-executed.** Claude Code read Composio's docs and live tool schemas (the tool slugs come
  from there), wrote the code, tests, replay scoring, reports, diagram and docs, and ran them.
- **Human-verified.** I reviewed the output and sent back what was wrong. For example, the first
  diagrams drew Composio as a step after the gateway; I pointed out that it executes tools
  inside the agent loop, and the diagram was redrawn. Every claim in this README is backed by
  a check:
  - 48 tests;
  - the router scored on the labelled and held-out sets;
  - live isolation and Slack runs (`evidence/`);
  - a read of every agent reply in the replay.

  These checks found an isolation check that passed for the wrong reason (rewritten before any
  evidence was kept) and leftover write scopes on the read auth config (removed and
  re-verified).
