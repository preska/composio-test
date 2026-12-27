# Northwind HR and IT helpdesk

A Slack helpdesk prototype for HR and IT requests at Northwind, a fictional company. Application
code routes each request: a fixed workflow changes home addresses, an agent on Claude Haiku handles
routine questions and IT tickets, and sensitive changes wait for a named approver. Every tool call
runs through [Composio](https://docs.composio.dev) under a named identity: the employee who asked,
the approver, or the ticket service account.

**Want to try it in your own AWS account?** Follow the
[AWS deployment guide](deploy/agentcore/README.md): it needs an AWS account and a Slack workspace,
starts in dry run, and ends with a 10-minute demo script.

**Contents:** [1. Setup](#1-setup) ([with a coding agent](#set-up-with-a-coding-agent)) · [2. Results](#2-results) · [3. Architecture](#3-architecture) ·
[4. Security review](#4-security-review-northwind-deployment-considerations) ·
[How AI tools were used](#how-ai-tools-were-used)

## 1. Setup

### Overview

| | |
|---|---|
| **Purpose** | Handle routine HR and IT requests in Slack while limiting the agent to the requester's own HR record |
| **Capabilities** | Answer policy questions, read the requester's own record, change their home address, open IT tickets, route sensitive requests to an approver |
| **Out of scope** | A production HR system and identity provider (a CSV roster stands in), private ticketing, multiple instances, automatic retry |

### Set up with a coding agent

Open the repository in Claude Code, Codex, Cursor or another coding agent and paste:

```text
Set up this repository by following AGENTS.md, stage by stage. Do everything you can
yourself, stop where it says STOP, and tell me exactly what I need to do at each step
that needs my accounts. Never show or commit secrets, and keep DRY_RUN=1 unless I ask
for a live run.
```

The coding agent installs and tests without any accounts; the replay needs only Claude API access.
For live runs it prepares each step and hands you the sign-ins and console work. [`AGENTS.md`](AGENTS.md) is the runbook it follows;
the manual steps are below.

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
| `scripts/`, `tests/` | Live isolation check, diagram script; 183 offline tests |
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
docker compose up -d --wait                     # PostgreSQL on 127.0.0.1:5433
.venv/bin/python -m helpdesk db init            # creates the databases, roles and tables
ant auth login                                  # or set ANTHROPIC_API_KEY in .env
.venv/bin/pytest                                # 183 tests, no accounts needed
```

`db init` is safe to repeat; run it again after an update. To use your own server, set
`DATABASE_URL`, and `DATABASE_ADMIN_URL` for the `db init` command.

### Connect the live accounts

1. Set `COMPOSIO_API_KEY` in `.env`.
2. In Google Cloud, enable the Sheets API. Configure an External OAuth consent screen in
   **Testing** with your test accounts and only the `spreadsheets.readonly` scope. Create a Web
   client with redirect URI `https://backend.composio.dev/api/v3/toolkits/auth/callback`.
3. In Composio **Auth Configs**, create these and put each `ac_...` ID in `.env`:

   | Auth config | Toolkit | Authentication | `.env` setting |
   |---|---|---|---|
   | `googlesheets-employee-read` | googlesheets | Your client from step 2, `spreadsheets.readonly` only | `SHEETS_EMPLOYEE_READ_AUTH_CONFIG_ID` |
   | `googlesheets-employee-write` | googlesheets | Composio managed | `SHEETS_EMPLOYEE_WRITE_AUTH_CONFIG_ID` |
   | `googlesheets-hr-admin` | googlesheets | Composio managed | `SHEETS_READWRITE_AUTH_CONFIG_ID` |
   | `github-tickets` | github | `repo` scope | `GITHUB_AUTH_CONFIG_ID` |

   Set `GITHUB_TICKETS_REPO` to the `owner/repo` that tickets go to.

4. In the HR admin's Google account, import `sample-data/employees.csv` as the master sheet
   (keep the row order). Create a record sheet per test employee (header in row 1, their row in
   row 2), shared only with them. Put the sheet IDs in `.env`.
5. Connect each identity. Each command prints a Connect Link (valid about 10 minutes), waits
   while you sign in as that identity, then prints the `ca_...` ID and the `.env` setting it
   belongs in:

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
   `/invite @helpdesk` in both, and fill in the Slack section of `.env`.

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

Follow **[Deploy the helpdesk to your AWS account](deploy/agentcore/README.md)**, step by step. The
bot is the same, with the model on Bedrock, secrets in Secrets Manager and the audit log in Amazon RDS
for PostgreSQL; see [Hosted on AWS](#hosted-on-aws).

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

The live [isolation check](evidence/isolation_20261220T032452Z.txt) passed all 12 checks. Each
employee could read their own record. Google refused reads of other records and writes made with the
read-only connection. Composio refused another employee's connected account and its code sandbox.

- **Reproducing the results:** the replay needs only Claude API access. The cache isn't in the
  repository, so a first run calls the model, and wording, latency and borderline categories can
  differ from the published run. The live run needs the accounts above.
- **Labelled scores are optimistic:** the keyword rules were written after reading the sample
  requests. On the held-out requests, category accuracy was 35/40, and all five misses still took
  the expected route.
- **Failure cases:** when the policies don't cover a question, the agent hands it off (`req_008`).
  When the agent asked for another employee's record, the gateway refused the call and logged it
  ([live run](evidence/live_agent_E1010_20261218T221213Z.txt)).
- **Not scored:** answer quality. The result check rejected none of the 63 agent answers, but
  it checks factual claims, not the quality of advice.

## 3. Architecture

![As-is architecture: Slack adapter, helpdesk, agent and gateway in one Python process, on your machine or on Amazon Bedrock AgentCore; the model is called on the Claude API or Amazon Bedrock; the gateway routes each request, authorizes every model and tool call, and executes tools through Composio sessions that hold each user's OAuth tokens for Google Sheets and GitHub; approvers decide sensitive requests in Slack; every step is written to PostgreSQL, where the audit log is append-only.](docs/architecture.svg)

1. **Message:** the Slack adapter calls `Helpdesk.handle()`.
2. **Intake:** the gateway checks the roster, masks personal data, classifies (rules and model)
   and routes in code.
3. **Agent loop:** every model call, tool call and answer passes through the gateway; tools are
   offered for 4 turns.
4. **Tool execution:** a Composio session per user and tool, pinned to one connected account,
   calls the API with that user's OAuth token.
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
| Composio: Connect Link · Session · Connected account | Composio SDK (`access.ComposioExecutor`) | Hosted sign-in · one session per user and tool, pinned to one account · stores and refreshes the user's OAuth tokens |

◐ partially implemented.

**Ambiguous requests.** Keyword rules and the model classify each request separately. If either
marks it sensitive, the sender can't be verified, or the model classifier is unavailable, the
request goes to human review. The fixed workflow runs only when both say `address_change`. Anything
else, including non-sensitive requests the classifiers disagree on, goes to the agent, which can only
answer, read the requester's own record, open an IT ticket or hand off.

### Hosted on AWS

![Hosted on AWS: Slack sends signed events to API Gateway; a Lambda function checks the signature and queues each request in SQS; a second Lambda function delivers them in order to one AgentCore session running the helpdesk, which checks the signature again, calls Claude on Amazon Bedrock and, when live, Composio, keeps its state in a private Amazon RDS for PostgreSQL database, and replies to Slack directly.](deploy/agentcore/architecture.svg)

The helpdesk process above runs unchanged inside one AgentCore session. AgentCore stops when idle,
so Slack reaches it over HTTPS through a small relay and a queue instead of Socket Mode. A request
that stops midway is never repeated: it may already have changed a record.
[How it works](deploy/agentcore/README.md#how-it-works) explains each choice.

### Database

The model has no database access: no SQL, no connection, only the three gateway tools. The
gateway's own code runs fixed, parameterized statements, as a role with only the rights it needs.

| Practice | How |
|---|---|
| Least privilege | `helpdesk_app` runs the helpdesk: no DDL, no deletes. A separate administrator owns the tables and is used only by `db init`. `helpdesk_auditor` is read-only |
| Append-only audit log | The `audit` schema (tool calls, events) accepts inserts only from the helpdesk. The gateway writes it, never the model |
| Separate schemas | `helpdesk` (working state), `audit`, `cache` (model responses). Replays and the demo use databases of their own |
| Safe under races | An approval is claimed in one atomic update, so two clicks can't run it twice. Queued Slack requests carry an idempotency key |
| Limits | Statement timeout 5 s, lock timeout 2 s, idle transaction timeout 30 s |
| Connections | A small pool that replaces dropped connections. On AWS: TLS with the server verified, IAM sign-in, no stored password |

Left out on purpose: row-level security (one company, so no tenants to separate), `pgvector` (the
agent has no long-term memory), and PgBouncer (one process with at most 4 connections). Add them if
the helpdesk serves several companies, remembers past conversations, or runs many instances.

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
| Which account a call uses | Session pinned to one connected account; OAuth scopes at Google |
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

### Known limitations

- The result check catches unsupported claims, such as a ticket that was never opened; it can't judge advice.
- Address changes update the employee's record sheet and approved changes update the master sheet. Nothing syncs the two.
- Prompt injection is contained, not prevented: it can steer wording, not identity or reach.
- The two classifiers can make the same mistake. A misrouted address change can still write only the sender's own address.
- The HR admin connection keeps default Sheets scopes; the gateway limits it.
- One process handles requests in order; running several at once is untried. Masking is pattern-based; test sets are small and synthetic.

Assumptions: employees may change their own home address without approval; home addresses are
US street addresses (for a PO box or an address outside the US, the helpdesk asks again); each
record sheet holds the employee's row in row 2 with the address in column M; the People team
updates payroll from the address ticket.

Not implemented: the HR system and identity provider as sources of truth, Northwind's ticketing
system, multiple instances. Coded but not run: the model on Vertex AI.

## 4. Security review: Northwind deployment considerations

Summary below. Gaps, production needs and the questions for Northwind before rollout are in the
one-page [`SECURITY.md`](SECURITY.md).

| Question | Answer |
|---|---|
| **Whose identity does each action run as?** | Never the agent's. Employees read their record (read-only connection) and change their address (write connection) through their own Composio connected accounts. Approved record changes run as the approver, and tickets as the `ticket_bot` service account. No shared admin account reads or changes records. |
| **Where are tokens and credentials stored?** | OAuth tokens stay in Composio, which refreshes them; the helpdesk stores only `ca_...` IDs. Composio, Slack and model keys are in a git-ignored `.env`; production needs a secret manager. |
| **What can and can't the agent do?** | Can answer from policies, make up to 3 reads of 7 non-sensitive fields in the requester's record, open one IT ticket and hand off to the People team. Can't choose its route or identity, read others' records, write records, run code, or change pay, bank details or access. |
| **What requires approval?** | Head of People: manager, title and employment changes, offboarding, leave, other employees' records. IT Manager: privileged access. Pay and bank changes are never automated. |
| **What gets logged?** | Every request, classification, route, tool call (identity, arguments, success or failure, Composio log ID), approval and reply, in PostgreSQL; the helpdesk can add to the audit log but not change it. `helpdesk trail` prints one request. No retention policy yet. |
| **How does access end when an employee leaves?** | Marking them inactive in the roster stops their requests and calls; `helpdesk revoke` deletes their Composio connections. Both are manual; revoke also asks Composio to revoke the tokens at Google and GitHub, which hasn't been confirmed. |

## How AI tools were used

Claude Code wrote and ran the code; I made the design decisions and checked the results. The
Composio skill reviewed the integration against current docs and found the sandbox still
enabled (now off); the Claude API skill guided the model integration. Verification (183 tests,
labelled and held-out sets, the live isolation check, a live run of every route) caught an
isolation check passing for the wrong reason, write scopes on the read-only connection, the open
sandbox, and a resumed agent that ignored the approver; all were fixed and re-verified.
