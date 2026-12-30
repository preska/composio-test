# HR and IT helpdesk agent: reference architecture

**Contents:** [1. Overview](#1-overview) · [2. Use cases](#2-use-cases) ·
[3. Solution architecture](#3-solution-architecture) · [4. Technical design](#4-technical-design) ·
[5. Deployment](#5-deployment) · [6. How AI tools were used](#6-how-ai-tools-were-used)

## 1. Overview

A Slack helpdesk that answers HR and IT questions, updates records and opens tickets, without giving
the AI agent broad access to employee data. It is a working prototype with sample data.

- **Acts as the user.** Calls to HR records run through the employee's or approver's own Google account,
  so Google enforces access too.
- **Routes in code.** Keyword rules and Claude both classify each request; either can send it to a person.
- **Asks before sensitive changes.** Approving runs only the calls fixed when the request was made.
- **Records every step.** The audit log is append-only for the helpdesk.

In testing, all 70 labelled requests took the expected route; see the [results](reports/README.md).

## 2. Use cases

| Request | Handled by |
|---|---|
| Policy question, or a look at your own HR record | Agent |
| Laptop or standard access problem | Agent, which opens a ticket |
| Home address change | Fixed workflow, not the agent |
| Manager or title change, leave, offboarding | Head of People |
| Admin or production access | IT Manager |
| Pay or bank details | Head of People; never changed by the helpdesk |

## 3. Solution architecture

![As-is architecture: Slack adapter, helpdesk, agent and gateway in one Python process, on your machine or on Amazon Bedrock AgentCore; the model is called on the Claude API or Amazon Bedrock; the gateway routes each request, authorizes every model and tool call, and executes tools through Composio sessions that hold each user's OAuth tokens for Google Sheets and GitHub; approvers decide sensitive requests in Slack; every step is written to PostgreSQL, where the audit log is append-only.](docs/architecture.svg)

1. An employee posts in Slack.
2. The gateway checks who they are, masks personal details, classifies the request and picks a route.
3. The agent, the address workflow or an approver handles it. Every model and tool call goes through the
   gateway.
4. Composio makes each call with the right person's OAuth token.
5. The reply goes back to Slack, and every step is saved in PostgreSQL.

**Stack:** Python, Claude Haiku (Claude API or Amazon Bedrock), Composio, Slack, Google Sheets (HR records), GitHub Issues (tickets) and
PostgreSQL. More detail: [architecture](docs/architecture.md), [AWS hosting](deploy/agentcore/README.md#how-it-works) and [other documents](docs/README.md).

## 4. Technical design

| Decision | Why | Trade-off |
|---|---|---|
| Route in code, before the agent runs | The agent can't choose its route or approve a change | One extra model call per request |
| Two independent classifiers; either can send a request to a person | More checkable than a model's own confidence score | Some harmless questions go to review |
| One gateway for all model and tool calls | Access rules sit in one place | One critical component |
| One Composio session per person and tool | Composio also enforces the tool and account limits | More sessions to manage |
| Read-only Google connection for reads | Google refuses writes made with it | Two sign-ins per employee |

**Known limits**

- Prompt injection can influence the agent's wording and tool choice, but not its identity or reach.
- Employee record sheets and the master sheet aren't synced.
- Requests are handled one at a time.
- Vertex AI support is coded but not run (◐ in the diagram).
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

To host the bot on AWS instead, follow the [AWS deployment guide](deploy/agentcore/README.md).

### Install and test

```bash
git clone -b aws-hosting https://github.com/preska/composio-test.git && cd composio-test
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
[ -f .env ] || cp .env.example .env              # never overwrites an existing .env
chmod 600 .env
docker compose up -d --wait                     # PostgreSQL on 127.0.0.1:5433
.venv/bin/python -m helpdesk db init            # safe to repeat
.venv/bin/pytest                                # 190 tests, no accounts needed
ant auth login                                  # or set ANTHROPIC_API_KEY in .env
.venv/bin/python -m helpdesk ask --as E1010 "How many vacation days do I get?"   # dry run; expect 20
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

## 6. How AI tools were used

**What I used them for:** Claude Code wrote and ran the code, with the Composio and Claude API skills so it worked
from current docs. I decided what to build and how it should work.

**How I checked the output:** Offline tests, 100 sample requests and 40 held-out ones, then live runs against real
accounts. I didn't take a pass at face value: one account isolation check was passing for the wrong reason, so it
was fixed and rerun. The numbers are in the [results](reports/README.md).
