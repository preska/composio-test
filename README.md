# HR and IT helpdesk agent: reference architecture

**Contents:** [1. Overview](#1-overview) · [2. Use cases](#2-use-cases) ·
[3. Solution architecture](#3-solution-architecture) · [4. Technical design](#4-technical-design) ·
[5. Deployment](#5-deployment)

## 1. Overview

A Slack helpdesk that answers HR and IT questions, updates records and opens tickets, without giving
the AI agent broad access to employee data. It is a working prototype with sample data.

- **Acts as the user.** Calls to HR records run through the employee's or approver's own Google account,
  so Google enforces access too.
- **Routes in code.** Keyword rules classify clear requests, and Claude the rest; either can send one to a
  person. The others go to an HR, IT or general agent ([how it works](docs/classification.md)).
- **Asks before sensitive changes.** Approving runs only the calls fixed when the request was made.
- **Records every step.** The audit log is append-only for the helpdesk.

In testing, all 70 labelled requests took the expected route; see the [results](reports/README.md).

## 2. Use cases

| Request | Handled by |
|---|---|
| Policy question, your own HR record or PTO balance | HR Agent |
| Laptop, VPN or standard access problem | IT Agent, which can open a ticket |
| Both at once, or a general question | HR and IT agents together, or General Agent |
| New employee joining | Fixed workflow: a task for the People team and a ticket for IT |
| Home address change | Fixed workflow, not the agent |
| Manager or title change, leave, offboarding | Head of People |
| Admin or production access | IT Manager |
| Pay or bank details | Head of People; never changed by the helpdesk |

## 3. Solution architecture

![Architecture of the helpdesk, one Python process. Employees and approvers use Slack. Rules classify clear requests, an LLM classifier the unclear ones, and a router picks the HR, IT or General agent, a fixed workflow, or a person for approval. Each agent has its own guardrail policy for before, during and after it runs. A shared guardrail framework supplies the checks: identity and screening before execution; human approval and limits during execution; an answer check and a leak check after execution. Model calls go through the LLM gateway to Claude as masked text. Every tool call is authorized in the tool gateway, then Composio runs it in a user session with that user's OAuth token against Google Sheets for HR records and GitHub for IT tickets. PostgreSQL holds working state, an append-only audit log covering every agent, and a model cache.](docs/architecture.svg)

1. An employee posts in Slack.
2. The helpdesk checks who they are and masks personal details. Rules classify clear requests and Claude the
   unclear ones; then code picks the route.
3. An HR, IT or General agent, a fixed workflow or an approver handles it. Each agent works within its own
   guardrail policy. Model calls go through the LLM gateway, and every tool call is authorized in the tool gateway.
4. Composio makes each call with the right account's OAuth token.
5. The agent's answer is checked, and the reply goes back to Slack.
6. PostgreSQL keeps the working state and an append-only record of every step.

**Stack:** Python, Claude Haiku, Composio, Slack, Google Sheets (HR records), GitHub Issues (tickets) and
PostgreSQL. More detail: [architecture](docs/architecture.md) and [other documents](docs/README.md).

### Guardrails

Every agent has its own guardrail policy, set by what it does and how much harm it could do. A shared framework
enforces those policies in code, so each agent gets the same standards and one audit log.

| Stage | Shared framework |
|---|---|
| Before execution | Checks the sender is an active employee, masks personal details, and sends sensitive requests to a person |
| During execution | Allows only the agent's own tools, limits calls and model turns, authorizes every tool call, and requires human approval for sensitive changes |
| After execution | Holds back replies with personal details, false claims of actions, or numbers with no source, and passes the request to a person |

| Agent | What reaches it | Its tools, and most calls per request | Turns |
|---|---|---|---:|
| HR | HR questions that aren't sensitive | Read the sender's own record (3) or PTO balance (1), hand off (1) | 4 |
| IT | Device, sign-in, VPN and standard access requests | Open a ticket (1), hand off (1); no HR data | 3 |
| General | Everything else | Hand off (1); no data, no tickets | 2 |

To add an agent, give it a policy in `gateway/policy.py`; the shared checks apply automatically.

## 4. Technical design

| Decision | Why | Trade-off |
|---|---|---|
| Route in code, before the agent runs | The agent can't choose its route or approve a change | Unclear requests need an extra model call |
| Rules first, Claude when they can't decide; either can send a request to a person | Clear requests are fast and predictable, and every decision names its rule or reason | A clear, harmless-looking match gets no second opinion |
| Separate HR, IT and general agents, each with its own guardrail policy | Each holds only the tools and limits it needs | A request sent to the wrong agent is handed off instead of finished |
| One gateway for all model and tool calls | Access rules sit in one place | One critical component |
| One Composio session per person and tool | Composio also enforces the tool and account limits | More sessions to manage |
| Read-only Google connection for reads | Google refuses writes made with it | Two sign-ins per employee |

**Known limits**

- Reply checks cover facts and common personal details (addresses, emails, phone, ID and account numbers), not
  names, tone or legal compliance.
- Prompt injection can influence the agent's wording and tool choice, but not its identity or reach. There is no
  dedicated detector for it.
- There is an audit log, but no live monitoring or alerts.
- PTO balances are mock data, and the model's confidence score isn't calibrated.
- Employee record sheets and the master sheet aren't synced.
- Requests are handled one at a time.
- Bedrock and Vertex AI support is coded but not run.
- Use test accounts, not real employee data. [`SECURITY.md`](SECURITY.md) covers each control and its limits.

## 5. Deployment

### Prerequisites

| Requirement | Needed for |
|---|---|
| Python 3.12+ and Docker (running) | Everything |
| Claude API access: the [`ant` CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) or an API key | Everything |
| Slack workspace where you can install apps | The bot |
| Composio project, Google Cloud project, 3 Google accounts, GitHub repository with Issues on | Live runs |

With a coding agent, paste: `Set up this repository by following AGENTS.md. Stop where it says STOP.`

### Install and test

```bash
git clone https://github.com/preska/composio-test.git && cd composio-test
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
[ -f .env ] || cp .env.example .env              # never overwrites an existing .env
chmod 600 .env
docker compose up -d --wait                     # PostgreSQL on 127.0.0.1:5433
.venv/bin/python -m helpdesk db init            # safe to repeat
.venv/bin/pytest                                # 237 tests, no accounts needed
ant auth login                                  # or set ANTHROPIC_API_KEY in .env
.venv/bin/python -m helpdesk ask --as E1010 "How many vacation days do I get?"   # dry run; expect 20
.venv/bin/python -m helpdesk routing-demo       # 10 requests, how each is classified and routed
```

### Example environment file

`.env.example`, without its comments. Fill in values that are empty or end in `...`. Never commit `.env`.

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

# Demo: show how each request was classified
SHOW_CLASSIFICATION=0

# Slack
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
SLACK_HELPDESK_CHANNEL=C...
SLACK_APPROVALS_CHANNEL=C...
SLACK_USER_MAP=U...:E1010,U...:E1030,U...:E1005
```

### Connect the live accounts

For a dry run in Slack, do only step 7. Live runs need every step.

1. Set `COMPOSIO_API_KEY` in `.env`.
2. In [Google Cloud](https://console.cloud.google.com), enable the Google Sheets API. Under **Google Auth
   Platform**, set the audience to **External**, leave it in **Testing**, and add the 3 Google accounts as
   test users. Add the scope `https://www.googleapis.com/auth/spreadsheets.readonly`. Create a **Web
   application** client with this redirect URI:
   `https://backend.composio.dev/api/v3/toolkits/auth/callback`
3. In Composio **Auth Configs**, create these and put each `ac_...` ID in `.env`. For the first, set
   **Redirect URI** to exactly the one in step 2:

   | Auth config | Toolkit | Authentication | `.env` setting |
   |---|---|---|---|
   | `googlesheets-employee-read` | googlesheets | Your own credentials: the client from step 2, with only the `spreadsheets.readonly` scope | `SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID` |
   | `googlesheets-employee-write` | googlesheets | Composio managed | `SHEETS_EMPLOYEE_WRITE_AUTH_CONFIG_ID` |
   | `googlesheets-hr-admin` | googlesheets | Composio managed | `SHEETS_READWRITE_AUTH_CONFIG_ID` |
   | `github-tickets` | github | `repo` scope | `GITHUB_AUTH_CONFIG_ID` |

   Set `GITHUB_TICKETS_REPO` to the `owner/repo` for tickets.
4. In the HR admin's Google account, import `sample-data/employees.csv` as the master sheet. Keep the row
   order, and share it with no one. Then create one sheet each for employees `E1010` and `E1030`, with the
   CSV header in row 1 and only their row in row 2. Share each with that employee only, as **Editor**.
   Put the 3 sheet IDs in `.env`.
5. Connect each identity below. The command prints a link; open it signed in as that account, then put the
   `ca_...` ID it prints in `.env`:

   ```bash
   .venv/bin/python -m helpdesk connect E1010 --config read     # repeat for each row and config
   ```

   | `user_id` | `--config` | Sign in as | `.env` setting |
   |---|---|---|---|
   | `E1010` (Employee A) | `read` · `write` | Employee A's Google account | `CONNECTION_A_ID` · `CONNECTION_A_WRITE_ID` |
   | `E1030` (Employee B) | `read` · `write` | Employee B's Google account | `CONNECTION_B_ID` · `CONNECTION_B_WRITE_ID` |
   | `E1005` (HR admin) | `admin` | The HR admin's Google account | `CONNECTION_ADMIN_ID` |
   | `ticket_bot` | `github` | The GitHub account that opens tickets | `CONNECTION_TICKET_BOT_ID` |

   Google ends the `read` sign-ins after 7 days while the app is in **Testing**. Run `connect` again and
   update the ID.
6. Check that each employee can reach only their own record; expect `12/12 checks passed`:

   ```bash
   .venv/bin/python scripts/isolation_check.py
   ```

7. At [api.slack.com/apps](https://api.slack.com/apps), create an app from
   [`docs/slack-manifest.yaml`](docs/slack-manifest.yaml) and install it (bot token, `xoxb-`). Under **Basic
   Information → App-Level Tokens**, create a token with `connections:write` (`xapp-`). Create `#ask-hr-it`
   and a private `#hr-approvals`, and run `/invite @helpdesk` in both. Put the tokens, channel IDs and
   `SLACK_USER_MAP` in `.env`. Each Slack account maps to one employee: `E1010` and `E1030` ask, `E1005`
   approves HR changes and `E1006` approves admin access.

### Run the bot

```bash
.venv/bin/python -m helpdesk check --model      # names anything still missing
.venv/bin/python -m helpdesk slack              # dry run: calls are logged, not made

# Live: changes real sheets and opens real tickets
DRY_RUN=0 LIVE_USERS=E1010,E1030,E1005,ticket_bot .venv/bin/python -m helpdesk slack
```

For a dry run, `check` can still list Composio settings as missing. Problems? See
[troubleshooting](docs/usage.md#troubleshooting).

### Replay the sample requests

Always a dry run. The first replay of all 100 requests takes about 3 minutes and costs a few cents.

```bash
.venv/bin/python -m helpdesk replay --save      # 100 sample requests
.venv/bin/python -m helpdesk report             # writes reports/results.md
.venv/bin/python -m helpdesk replay --file sample-data/holdout.jsonl --save      # 40 held-out requests
.venv/bin/python -m helpdesk report --from data/holdout_latest.json --out reports/holdout.md
```
