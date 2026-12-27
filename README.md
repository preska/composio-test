# Northwind HR and IT helpdesk

**Contents:** [1. Overview](#1-overview) · [2. Use cases](#2-use-cases) ·
[3. Solution architecture](#3-solution-architecture) · [4. Technical design](#4-technical-design) ·
[5. Deployment](#5-deployment)

## 1. Overview

A Slack helpdesk prototype for HR and IT requests at Northwind, a fictional company. Application
code routes each request: a fixed workflow changes home addresses, an agent on Claude Haiku handles
routine questions and IT tickets, and sensitive changes wait for a named approver. Every tool call
runs through [Composio](https://docs.composio.dev) under a named identity: the employee who asked,
the approver, or the ticket service account.

**The problem.** An agent that touches HR records raises a practical question: how can it be
useful without being trusted with everyone's data? This project answers it with working code and
recorded live runs; see the [results](reports/README.md).

**Key benefits**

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

## 2. Use cases

| An employee asks to | What happens |
|---|---|
| Get an answer about company policy | The agent answers in the thread, or hands off to the People team if the policies don't cover it |
| Check their own HR record | The agent reads the field as that employee and replies by direct message |
| Report a laptop or access problem | The agent opens a GitHub issue for IT |
| Change their home address | A fixed workflow updates their record and opens a ticket for payroll |
| Change a manager or title, take leave, or offboard someone | The Head of People decides |
| Get admin or production access | The IT Manager decides |
| Change pay or bank details | The Head of People reviews it; the helpdesk never makes the change |

**Who it is for:** engineers and architects who want a working example of an agent that acts on personal
records under each user's own identity, with approval for sensitive changes.

## 3. Solution architecture

![As-is architecture: Slack adapter, helpdesk, agent and gateway in one Python process, on your machine or on Amazon Bedrock AgentCore; the model is called on the Claude API or Amazon Bedrock; the gateway routes each request, authorizes every model and tool call, and executes tools through Composio sessions that hold each user's OAuth tokens for Google Sheets and GitHub; approvers decide sensitive requests in Slack; every step is written to PostgreSQL, where the audit log is append-only.](docs/architecture.svg)

### How a request flows

1. **Message:** the Slack adapter calls `Helpdesk.handle()`.
2. **Intake:** the gateway checks the roster, masks personal data, classifies (rules and model)
   and routes in code.
3. **Agent loop:** every model call, tool call and answer passes through the gateway; tools are
   offered for 4 turns.
4. **Tool execution:** a Composio session calls the API with that user's OAuth token.
5. **Human approval:** approve runs only the calls fixed when the card was created: record changes
   as the approver, tickets as `ticket_bot`. Reject runs nothing. The requester then gets a reply
   with the decision.

### Components and integrations

| Part | Role |
|---|---|
| Slack | Where employees ask and approvers decide |
| Gateway | Checks identity, classifies, routes, and authorizes every model and tool call |
| Agent | Runs the model and tool loop through the gateway |
| Claude | Classifies requests and writes the agent's answers |
| Composio | Holds each user's OAuth tokens and makes calls as that user |
| Google Sheets · GitHub | HR records · tickets |
| PostgreSQL | Requests, approvals, paused runs and the audit log |

[`docs/architecture.md`](docs/architecture.md) maps each component to its code and covers routing, the
database and trust boundaries. [`docs/`](docs/README.md) lists the other documents. For the hosted version, see [how it works on AWS](deploy/agentcore/README.md#how-it-works).

## 4. Technical design

**Technology stack:** Python 3.12, Claude Haiku on the Claude API or Amazon Bedrock, Composio, Slack Bolt and PostgreSQL.

### Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Route in code before the agent runs | The agent can't choose its own route or approve a sensitive change | One classification call per request |
| Two classifiers, no confidence score | A model's self-reported confidence isn't calibrated; agreement between two methods can be checked | Some harmless questions go to review |
| One gateway in front of model and tools | Authorization rules sit in one place and are tested there | One component to harden |
| One Composio session per identity and tool, pinned, sandbox off | Composio also enforces the allowlist and account ownership | Sessions persist after a restart |
| Read-only OAuth for employee reads | Google itself refuses writes | Two connections per employee |
| Claude Haiku behind one model client | Lowest cost; provider swappable | Masked text leaves the helpdesk |

### Security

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

### Known limits

- Address changes update the employee's record sheet and approved changes update the master sheet. The two sheets aren't synced.
- The two classifiers can make the same mistake. A misrouted address change can still write only the sender's own address.
- One process handles requests one at a time, in order. Masking is pattern-based. The test sets are small and synthetic.
- Vertex AI support is coded but not run (◐ in the diagram).
- Prompt injection can steer the agent's wording and tool choice, but not its identity or reach.
  [`SECURITY.md`](SECURITY.md) lists the limits of each security control.

Assumptions: employees may change their own home address without approval; home addresses are
US street addresses (for a PO box or an address outside the US, the helpdesk asks again); each
record sheet holds the employee's row in row 2 with the address in column M; the People team
updates payroll from the address ticket.

## 5. Deployment

### Prerequisites

| Requirement | Needed for |
|---|---|
| Python 3.12+ (dependencies pinned in `requirements.txt`) | Everything |
| Docker, or your own PostgreSQL 16+ | Everything |
| Claude API access (`ant auth login` or `ANTHROPIC_API_KEY`) | Everything |
| Composio project, Google Cloud project, 3 Google accounts, a GitHub repository | Live runs |
| Slack workspace | The bot |

To host the bot on AWS instead, follow the [AWS deployment guide](deploy/agentcore/README.md).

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

### Example environment file

`cp .env.example .env` creates this file, with a comment on each setting. Values shown as `...` or
left empty are yours to fill in.

```dotenv
# Model
MODEL_PROVIDERS=anthropic
ANTHROPIC_API_KEY=
ANTHROPIC_MODEL=claude-haiku-5-5

# Composio project API key
COMPOSIO_API_KEY=

# Composio auth configs
SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID=ac_...
SHEETS_EMPLOYEE_WRITE_AUTH_CONFIG_ID=ac_...
SHEETS_READWRITE_AUTH_CONFIG_ID=ac_...
GITHUB_AUTH_CONFIG_ID=ac_...

# Google Sheets
SHEET_ADMIN_ID=
SHEET_A_ID=
SHEET_B_ID=

# Identities
EMPLOYEE_A_ID=E1010
EMPLOYEE_B_ID=E1030
HR_ADMIN_EMPLOYEE_ID=E1005
IT_APPROVER_EMPLOYEE_ID=E1006
TICKET_BOT_USER_ID=ticket_bot

# Connected accounts, from step 5
CONNECTION_A_ID=
CONNECTION_B_ID=
CONNECTION_A_WRITE_ID=
CONNECTION_B_WRITE_ID=
CONNECTION_ADMIN_ID=
CONNECTION_TICKET_BOT_ID=

# Tickets
GITHUB_TICKETS_REPO=owner/repo

# Execution mode
DRY_RUN=1
LIVE_USERS=

# Slack
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
SLACK_HELPDESK_CHANNEL=C...
SLACK_APPROVALS_CHANNEL=C...
SLACK_USER_MAP=U...:E1010,U...:E1030,U...:E1005
```

> [!IMPORTANT]
> Never commit `.env`. The Composio API key can act as any connected user in the project.

### Connect the live accounts

Needed for live runs only.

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

If something fails, see [Troubleshooting](docs/usage.md#troubleshooting).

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
