# Northwind HR and IT helpdesk

A Slack helpdesk prototype for HR and IT requests at Northwind, a fictional company. Application
code routes each request: a fixed workflow changes home addresses, an agent on Claude Haiku handles
routine questions and IT tickets, and sensitive changes wait for a named approver. Every tool call
runs through [Composio](https://docs.composio.dev) under a named identity: the employee who asked,
the approver, or the ticket service account.

**Want to try it in your own AWS account?** Follow the
[AWS deployment guide](deploy/agentcore/README.md): it needs an AWS account and a Slack workspace,
starts in dry run, and ends with a 10-minute demo script.

**Contents:** [What it demonstrates](#what-it-demonstrates) · [1. Setup](#1-setup) ([with a coding agent](#set-up-with-a-coding-agent)) · [2. Results](#2-results) · [3. Architecture](#3-architecture) ·
[4. Security](#4-security) ·
[How AI tools were used](#how-ai-tools-were-used)

## What it demonstrates

An agent that touches HR records raises a practical question: how can it be useful without being
trusted with everyone's data? This project answers it with working code and recorded live runs:

- **Tools run as the person, not the bot.** Employees connect their own Google accounts through
  Composio, so Google itself enforces who can read what. In the live isolation check, Google or
  Composio refused all 10 attempts to go beyond what a connection allows.
- **Code decides, the model assists.** Keyword rules and Claude classify every request independently,
  and either one can send it to a person. All 70 labelled and held-out requests took the expected route.
- **Approval covers exact calls.** The calls are fixed when the approval card is created, and approving
  runs only those, with record changes made as the approver. A pending approval survives a restart.
- **One gateway controls the agent.** Every model call, tool call and answer passes through it. The agent
  holds no credentials, and its answers are checked against what actually happened before they are sent.
- **Every step is on record.** One command prints who asked, how the request was routed, who approved it
  and which calls ran.

The helpdesk answers policy questions, reads the requester's own record, changes their home address,
opens IT tickets and routes sensitive requests to an approver. Google Sheets holds the HR records,
GitHub Issues holds the tickets, and a CSV roster identifies employees.

## 1. Setup

### Set up with a coding agent

Open the repository in Claude Code, Codex, Cursor or another coding agent and paste:

```text
Set up this repository by following AGENTS.md, stage by stage. Do everything you can
yourself, stop where it says STOP, and tell me exactly what I need to do at each step
that needs my accounts. Never show or commit secrets, and keep DRY_RUN=1 unless I ask
for a live run.
```

The replay needs only Claude API access; live runs need your accounts. The runbook is
[`AGENTS.md`](AGENTS.md); the manual steps are below.

### Prerequisites

| Requirement | Needed for |
|---|---|
| Python 3.12+ (dependencies pinned in `requirements.txt`) | Everything |
| Docker, or your own PostgreSQL 16+ | Everything |
| Claude API access (`ant auth login` or `ANTHROPIC_API_KEY`) | Everything |
| Composio project, Google Cloud project, 3 Google accounts, a GitHub repository | Live runs |
| Slack workspace | The bot |

### Repository structure

| Path | Contents |
|---|---|
| `src/helpdesk/` | `pipeline.py` (request handling), `agent.py`, `approvals.py`, `store.py`, `__main__.py` (CLI) |
| `src/helpdesk/db.py`, `migrations/`, `compose.yaml` | PostgreSQL roles, tables and local server |
| `src/helpdesk/gateway/` | Intake, tool authorization, Composio execution, result check |
| `src/helpdesk/workflows/`, `adapters/` | Address-change workflow; Slack bot |
| `sample-data/` | Roster, policies, 100 sample and 40 held-out requests |
| `reports/`, `evidence/` | Generated reports and live-run records |
| `docs/` | Architecture diagram, Slack app manifest |
| `scripts/`, `tests/` | Live isolation check, diagram script; offline tests |
| `deploy/agentcore/` | Hosting on Amazon Bedrock AgentCore: step-by-step guide, demo script, image, stack |

### Configuration

Copy `.env.example` to `.env` (git-ignored); each variable is documented there.

| Variables | Controls |
|---|---|
| `MODEL_PROVIDERS`, `ANTHROPIC_*` | Model provider and model (`claude-haiku-5-5`) |
| `COMPOSIO_API_KEY`, `*_AUTH_CONFIG_ID`, `CONNECTION_*_ID` | Composio project, 4 auth configs, 6 connected accounts |
| `SHEET_*_ID`, `GITHUB_TICKETS_REPO` | The sheets and the only repository tickets may go to |
| `*_EMPLOYEE_ID`, `TICKET_BOT_USER_ID` | Test identities and approvers |
| `DATABASE_URL`, `DATABASE_AUTH` | PostgreSQL server; defaults to the one in `compose.yaml` |
| `DRY_RUN`, `LIVE_USERS` | Whether calls execute, and for which identities |
| `SLACK_*` | Bot tokens, channels, Slack-user-to-employee mapping |

> [!IMPORTANT]
> Never commit `.env`. The Composio API key can act as any connected user in the project.

### Install and test

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt   # installs src/helpdesk in editable mode
[ -f .env ] || cp .env.example .env              # never overwrites an existing .env
chmod 600 .env                                  # owner-only, before any secret goes in
docker compose up -d --wait                     # PostgreSQL on 127.0.0.1:5433
.venv/bin/python -m helpdesk db init            # creates the databases, roles and tables
ant auth login                                  # or set ANTHROPIC_API_KEY in .env
.venv/bin/pytest                                # 183 tests, no accounts needed
```

`db init` is safe to repeat; run it again after an update. To use your own server, set
`DATABASE_URL`, and `DATABASE_ADMIN_URL` for the `db init` command.

### Connect the live accounts

1. Set `COMPOSIO_API_KEY` in `.env`.
2. In [Google Cloud](https://console.cloud.google.com), enable the Sheets API. Under **Google Auth
   Platform** (Audience, Data Access, Clients), configure an External OAuth consent screen in
   **Testing** with the 3 Google accounts as test users and only the
   `https://www.googleapis.com/auth/spreadsheets.readonly` scope. Create a Web client with redirect
   URI `https://backend.composio.dev/api/v3/toolkits/auth/callback`.
3. In Composio **Auth Configs**, create these and put each `ac_...` ID in `.env`:

   | Auth config | Toolkit | Authentication | `.env` setting |
   |---|---|---|---|
   | `googlesheets-employee-read` | googlesheets | Your client from step 2, `spreadsheets.readonly` only | `SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID` |
   | `googlesheets-employee-write` | googlesheets | Composio managed | `SHEETS_EMPLOYEE_WRITE_AUTH_CONFIG_ID` |
   | `googlesheets-hr-admin` | googlesheets | Composio managed | `SHEETS_READWRITE_AUTH_CONFIG_ID` |
   | `github-tickets` | github | `repo` scope | `GITHUB_AUTH_CONFIG_ID` |

   Set `GITHUB_TICKETS_REPO` to the `owner/repo` that tickets go to.

4. In the HR admin's Google account, import `sample-data/employees.csv` as the master sheet
   (keep the row order: approvals write by row number) and share it with no one. Create a record
   sheet for each of Employee A and Employee B (on the first tab, the CSV header in row 1 and only
   their row in row 2), shared only with them. Put the 3 sheet IDs in `.env`.
5. Connect each identity. Each command prints a Connect Link (valid about 10 minutes), waits
   while you sign in as that identity, then prints the `ca_...` ID and the `.env` setting it
   belongs in. A private browser window helps you sign in to the right account:

   ```bash
   .venv/bin/python -m helpdesk connect E1010 --config read     # repeat per row below
   ```

   | `user_id` | `--config` | Sign in as | `.env` setting |
   |---|---|---|---|
   | `E1010` (Employee A) | `read` · `write` | Employee A's Google account | `CONNECTION_A_ID` · `CONNECTION_A_WRITE_ID` |
   | `E1030` (Employee B) | `read` · `write` | Employee B's Google account | `CONNECTION_B_ID` · `CONNECTION_B_WRITE_ID` |
   | `E1005` (HR admin) | `admin` | The HR admin's Google account | `CONNECTION_ADMIN_ID` |
   | `ticket_bot` | `github` | The GitHub account that opens tickets | `CONNECTION_TICKET_BOT_ID` |

6. Verify isolation; expect `12/12 checks passed`:

   ```bash
   .venv/bin/python scripts/isolation_check.py
   ```

7. At [api.slack.com/apps](https://api.slack.com/apps), create the app from
   [`docs/slack-manifest.yaml`](docs/slack-manifest.yaml) (Socket Mode) and install it to the workspace
   (the bot token, `xoxb-`). Under **Basic Information → App-Level Tokens**, create a token with
   `connections:write` (`xapp-`). Create `#ask-hr-it` and a private `#hr-approvals`, run
   `/invite @helpdesk` in both, and fill in the Slack section of `.env`. In `SLACK_USER_MAP`,
   map at least `E1010`, `E1030` and `E1005`; privileged-access approvals in Slack also need someone
   mapped to the IT Manager, `E1006`.

### Run the bot

```bash
DRY_RUN=0 LIVE_USERS=E1010,E1030,E1005,ticket_bot .venv/bin/python -m helpdesk slack
```

At startup the bot checks its settings, connections and model provider, and names anything
missing. A call runs live only if `DRY_RUN=0` and its identity is in `LIVE_USERS`.

| Symptom | Fix |
|---|---|
| `PostgreSQL at … did not accept the connection` | `docker compose up -d --wait`, then `helpdesk db init` |
| Startup lists missing settings | Run `helpdesk check` and fill in the named `.env` values |
| `no connected account configured for <user> / <tool>` | Set that identity's `CONNECTION_*_ID` |
| Calls are logged but nothing changes | Set `DRY_RUN=0` and add the identity to `LIVE_USERS` |
| Connect Link fails | It expired; request a new one |

Other commands (`.venv/bin/python -m helpdesk <command>`):

| Command | Purpose |
|---|---|
| `ask --as E1010 "<message>" [--live]` | One request without Slack |
| `demo` | One request per route, then the agent's failure cases |
| `approvals` · `approve <id> --as <emp>` · `reject <id> --as <emp> --reason "…"` | Decide approval items |
| `trail [<request_id>]` | The audit record for one request (default: the latest) |
| `db init` | Create or update the PostgreSQL databases, roles and tables |
| `check [--model]` | Name every setting still missing, never values; `--model` also verifies model credentials |
| `connect <user> --config <read\|write\|admin\|github>` · `connections <user>` | Connect an identity · list its connected accounts |
| `revoke <emp> [--yes]` | Delete an employee's Composio connections |

### Host on AWS (Amazon Bedrock AgentCore)

[Deploy the helpdesk to your AWS account](deploy/agentcore/README.md) is the step-by-step guide. The
helpdesk code is the same; the model runs on Bedrock, secrets are in Secrets Manager, the database is
Amazon RDS for PostgreSQL, and Slack connects over HTTPS instead of Socket Mode.
[How it works](deploy/agentcore/README.md#how-it-works) has the diagram and the reason for each choice.

### Replay the sample requests

```bash
.venv/bin/python -m helpdesk replay --save      # sample-data/requests.jsonl
.venv/bin/python -m helpdesk report             # writes reports/results.md
.venv/bin/python -m helpdesk replay --file sample-data/holdout.jsonl --save
.venv/bin/python -m helpdesk report --from data/holdout_latest.json --out reports/holdout.md
```

Requests take the same path as Slack messages, but tool calls are only authorized and logged.
The replay prints one line per request (route, category, outcome); `--save` copies the run to
`evidence/`. Model responses are cached locally, so a rerun reuses them; `--no-cache` calls the
model again.

## 2. Results

**Scenario.** 100 sample Slack requests from 47 employees, 30 labelled with the expected
category, plus 40 held-out requests written separately. The expected route is human
review for sensitive requests, the workflow for address changes, and the agent for everything else.

Dry-run replay on `claude-haiku-5-5` ([report](reports/results.md) ·
[log](reports/replay.log) · [raw run](evidence/replay_20261220T042732Z.json) ·
[held-out report](reports/holdout.md)):

| Measure | Result |
|---|---|
| Requests per route | Agent 48 · review 38 · workflow 14 |
| Route accuracy | Labelled 30/30 · held-out 40/40 |
| Category accuracy | Labelled 30/30 · held-out 35/40 |
| Sensitive requests that skipped review | 0 |
| Latency p50 / p95 | Agent 3.4 / 5.1 s · review 0.8 / 1.5 s · workflow 1.3 / 1.6 s |
| Model cost per request | $0.00047 at list prices; estimate if every request went to the agent: $0.00070 ([calculation](reports/results.md#compared-with-sending-every-request-to-the-agent-estimate)) |

Live run of every route through Composio ([full record](evidence/live_cli_20261220T0354Z.txt)),
excerpt:

```text
E1010: I moved. My new home address is 12 Test Street, Portland, OR 97201.
  route: workflow:address_change | address updated
  call: GOOGLESHEETS_VALUES_GET as E1010 -> ok (live)  log_id=log_xMMhYt7mmK3T
  call: GOOGLESHEETS_VALUES_UPDATE as E1010 -> ok (live)  log_id=log_241nz_FyBlgG
  call: GITHUB_CREATE_AN_ISSUE as ticket_bot -> ok (live)  log_id=log_qFQekci1dIE_

E1030: Please update my job title to Senior Account Executive.
  route: human_review | sent for approval (title_change)
  call: GOOGLESHEETS_VALUES_UPDATE as E1005 -> ok (live)  log_id=log_swLBicfKbyPc  [on approval]
  approval apr_c3bb3e3c16: executed, approver E1005, decided by E1005
```

The live [isolation check](evidence/isolation_20261221T034848Z.txt) passed all 12 checks. Each
employee could read their own record. Google refused reads of other records and writes made with the
read-only connection. Composio refused another employee's connected account and its code sandbox.

- **Reproducing the results:** the cache isn't in the repository, so a first replay calls the model,
  and wording, latency and borderline categories can differ from the published run.
- **The held-out set is the fairer test:** the keyword rules were written after reading the sample
  requests, but not the held-out ones. All five held-out category misses still took the expected route.
- **Failure cases:** when the policies don't cover a question, the agent hands it off (`req_008`).
  When the agent asked for another employee's record, the gateway refused the call and logged it
  ([live run](evidence/live_agent_E1010_20261218T221213Z.txt)).
- **Answers:** all 63 agent answers passed the result check, which compares factual claims with what
  actually happened. The scores cover routing and classification, not the quality of advice.

## 3. Architecture

![As-is architecture: Slack adapter, helpdesk, agent and gateway in one Python process, on your machine or on Amazon Bedrock AgentCore; the model is called on the Claude API or Amazon Bedrock; the gateway routes each request, authorizes every model and tool call, and executes tools through Composio sessions that hold each user's OAuth tokens for Google Sheets and GitHub; approvers decide sensitive requests in Slack; every step is written to PostgreSQL, where the audit log is append-only.](docs/architecture.svg)

1. **Message:** the Slack adapter calls `Helpdesk.handle()`.
2. **Intake:** the gateway checks the roster, masks personal data, classifies (rules and model)
   and routes in code.
3. **Agent loop:** every model call, tool call and answer passes through the gateway; tools are
   offered for 4 turns.
4. **Tool execution:** a Composio session calls the API with that user's OAuth token.
5. **Human approval:** approve runs only the calls fixed when the card was created: record changes
   as the approver, tickets as `ticket_bot`. Reject runs nothing. The requester then gets a reply
   with the decision.

| Component | Code | Role |
|---|---|---|
| Slack adapter · CLI | `adapters/slack.py` · `__main__.py` | Entry points |
| AgentCore adapter | `adapters/agentcore.py`, `deploy/agentcore/` | Hosts the helpdesk on AWS |
| Helpdesk | `pipeline.py` | Opens a gateway session, runs the agent, records the outcome |
| Intake | `gateway/screen.py`, `policy.route()`, `redact.py` | Roster check, masking, classification, routing |
| Agent | `agent.py` | Tool loop; no client, tool or credential of its own |
| Model client ◐ | `llm.py` | Claude API and Amazon Bedrock; Vertex AI coded, not run |
| Tool authorization | `policy.decide()`, `access.authorize()` | Allowlist, budgets, identity × tool × target |
| Tool execution | `gateway/tools.py`, `access.ComposioExecutor` | Composio sessions and calls |
| Result check | `checks.verify_result()` | Rejects false claims and unsupported numbers |
| Human approval | `approvals.py` | One named approver; runs only approved calls |
| Deterministic workflows | `workflows/address.py` | Fixed calls, no model |
| Store | `store.py`, `db.py`, `migrations/` | PostgreSQL: working state, append-only audit log, model cache |
| Composio: Connect Link · Session · Connected account | Composio SDK (`access.ComposioExecutor`) | Hosted sign-in · per-user session · stores and refreshes the user's OAuth tokens |

◐ partially implemented.

**Ambiguous requests.** Keyword rules and the model classify each request separately. If either
marks it sensitive, the sender can't be verified, or the model classifier is unavailable, the
request goes to human review. The fixed workflow runs only when both say `address_change`. Anything
else, including non-sensitive requests the classifiers disagree on, goes to the agent, which can only
answer, read the requester's own record, open an IT ticket or hand off.

### Database

What can reach the database is in [`SECURITY.md`](SECURITY.md#security-review).

| Practice | How |
|---|---|
| Least privilege | `helpdesk_app` runs the helpdesk: no DDL, no deletes. A separate administrator owns the tables and is used only by `db init`. `helpdesk_auditor` is read-only |
| Append-only audit log | The `audit` schema (tool calls, events) accepts inserts only from the helpdesk. The gateway writes it, never the model |
| Separate schemas | `helpdesk` (working state), `audit`, `cache` (model responses). Replays and the demo use databases of their own |
| Safe under races | An approval is claimed in one atomic update, so two clicks can't run it twice. Queued Slack requests carry an idempotency key |
| Limits | Statement timeout 5 s, lock timeout 2 s, idle transaction timeout 30 s |
| Connections | A small pool that replaces dropped connections. On AWS: TLS with the server verified, IAM sign-in, no stored password |

### Key design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Route in code before the agent runs | The agent can't choose its own route or approve a sensitive change | One classification call per request |
| Two classifiers, no confidence score | A model's self-reported confidence isn't calibrated; agreement between two methods can be checked | Some harmless questions go to review |
| One gateway in front of model and tools | Authorization rules sit in one place and are tested there | One component to harden |
| One Composio session per identity and tool, pinned, sandbox off | Composio also enforces the allowlist and account ownership | Sessions persist after a restart |
| Read-only OAuth for employee reads | Google itself refuses writes | Two connections per employee |
| Claude Haiku behind one model client | Lowest cost; provider swappable | Masked text leaves the helpdesk |

### Trust boundaries

| Boundary | Enforced by |
|---|---|
| Who may ask | Slack user mapped to an active roster employee |
| What the agent may call | Three gateway tools with per-request budgets |
| Whose data a call touches | `access.authorize()`: own record, own address cell, approved cells |
| Which account a call uses | One Composio session per user and tool, pinned to one connected account; OAuth scopes at Google |
| What the model sees | Masked message text, employee ID, policies, the record fields it asks for, ticket links and approval decisions |

How each connection authenticates:

| Connection | Local | On AWS |
|---|---|---|
| Employee, HR admin and `ticket_bot` accounts | OAuth 2.0 through Composio, one sign-in per connection: employees two (read-only and write), the others one | Same |
| Helpdesk to Composio | Project API key | Same, from Secrets Manager |
| Helpdesk to Slack | Bot token, and an app token for Socket Mode | Bot token; incoming requests are checked with the signing secret |
| Helpdesk to Claude | `ant auth login` or an API key | The runtime's IAM role, on Bedrock |
| Helpdesk to PostgreSQL | Password for the restricted `helpdesk_app` role | IAM sign-in as the same role |

Employees don't sign in to the helpdesk. Slack authenticates them, and `SLACK_USER_MAP` matches their
Slack ID to an employee.

### Limits and assumptions

- Address changes update the employee's record sheet and approved changes update the master sheet. The two sheets aren't synced.
- The two classifiers can make the same mistake. A misrouted address change can still write only the sender's own address.
- One process handles requests one at a time, in order. Masking is pattern-based. The test sets are small and synthetic.

Assumptions: employees may change their own home address without approval; home addresses are
US street addresses (for a PO box or an address outside the US, the helpdesk asks again); each
record sheet holds the employee's row in row 2 with the address in column M; the People team
updates payroll from the address ticket.

## 4. Security

[`SECURITY.md`](SECURITY.md) explains on one page how each control works, its limits (including prompt
injection), and the questions for Northwind before rollout. In short:

- **Identity:** calls run as the employee, the approver or `ticket_bot`, never as the agent.
- **Credentials:** OAuth tokens stay in Composio. The helpdesk's own keys are in `.env` locally and in
  Secrets Manager on AWS.
- **Agent limits:** it can't choose its route or identity, write records, or reach pay or bank details.
- **Approval:** sensitive changes need the Head of People or the IT Manager. Pay and bank changes are
  never automated.
- **Logging:** every request, call and decision is recorded. The helpdesk can add to the audit log but
  not change it.
- **Leavers:** marking someone inactive in the roster stops their requests and calls; `helpdesk revoke`
  deletes their connections.

## How AI tools were used

Claude Code wrote and ran the code; I made the design decisions and checked the results. The
Composio skill reviewed the integration against current docs and found the sandbox still
enabled (now off); the Claude API skill guided the model integration. Verification (offline tests,
labelled and held-out sets, the live isolation check, a live run of every route) caught an
isolation check passing for the wrong reason, write scopes on the read-only connection, the open
sandbox, and a resumed agent that ignored the approver; all were fixed and re-verified.
