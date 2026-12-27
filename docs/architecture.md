# Architecture

The diagram, request flow and design decisions are in the
[main README](../README.md#3-solution-architecture). This page has the detail behind them.

## Components

| Component | Code | Role |
|---|---|---|
| Slack adapter · CLI | `adapters/slack.py` · `__main__.py` | Entry points |
| Helpdesk | `pipeline.py` | Opens a gateway session, runs the agent, records the outcome |
| Input guardrails and routing | `gateway/rules.py`, `model_classifier.py`, `screen.py`, `policy.route()`, `redact.py` | Roster check, masking; rules, LLM classifier and the decision between them; routing |
| AI agent | `agent.py`, `policy.AGENTS` | HR, IT and General roles sharing one tool loop; no client, tool or credential of its own |
| LLM gateway ◐ | `gateway/model.py`, `llm.py` | Records each model call; Claude API, with Bedrock and Vertex coded, not run |
| Runtime guardrails: limits and authorization | `policy.AGENTS`, `policy.decide()`, `access.authorize()` | Each agent's own tools and limits, identity × tool × target. The policy enforcement point: no Composio call for a request skips it |
| Execution | `gateway/tools.py`, `access.ComposioExecutor` | Composio sessions and calls |
| Output guardrails: reply checks | `checks.verify_result()`, `redact.personal_details()` | Rejects false claims, unsupported numbers, personal details, tool names and overlong replies |
| Human approval | `approvals.py` | One named approver; runs only approved calls |
| Address and onboarding workflows | `workflows/` | Fixed calls; no model once the workflow starts |
| Classification panel | `panel.py` | Shows the classification and chosen agent in the terminal and Slack |
| Mock HR system | `mocks.py` | PTO balances from sample data |
| Store | `store.py`, `db.py`, `migrations/` | PostgreSQL: working state, append-only audit log, model cache |
| Composio: Connect Link · Session · Connected account | Composio SDK (`access.ComposioExecutor`) | Hosted sign-in · per-user session · stores and refreshes the user's OAuth tokens |

◐ partially implemented. In the code, the guardrails, the LLM gateway and the tool gateway are one
module, `src/helpdesk/gateway/`, with approvals in `approvals.py`. The diagram leaves out the CLI, a developer
entry point, and the clarifying question.

## How requests are routed

Keyword rules check every request. They decide alone when the match is sensitive, or is one clear, harmless
topic; otherwise Claude classifies it too. If either marks it sensitive, the sender can't be verified, or
Claude is needed and unavailable, the request goes to human review. A fixed workflow runs only when both agree. If
Claude isn't confident, the helpdesk asks for more detail. Anything else goes to the HR, IT or General agent, which
can only answer, read the requester's own record and PTO balance, open an IT ticket or hand off. See
[Classification and routing](classification.md).

## Database

The model can't reach the database: it has no SQL and no connection, only the gateway's tools.

| Practice | How |
|---|---|
| Least privilege | `helpdesk_app` runs the helpdesk: no DDL, no deletes. A separate administrator owns the tables and is used only by `db init`. `helpdesk_auditor` is read-only |
| Append-only audit log | The `audit` schema (tool calls, events) accepts inserts only from the helpdesk. Code writes it, never the model. A tool call is recorded before it runs and again with its result; personal details are masked |
| Separate schemas | `helpdesk` (working state), `audit`, `cache` (model responses). Replays and the demo use databases of their own |
| Safe under races | An approval is claimed in one atomic update, so two clicks can't run it twice. A Slack message is claimed the same way, so a repeated delivery is dropped |
| Limits | Statement timeout 5 s, lock timeout 2 s, idle transaction timeout 30 s |
| Connections | A small pool that replaces dropped connections. The local server accepts connections from this machine only |

## Trust boundaries

| Boundary | Enforced by |
|---|---|
| Who may ask | Slack user mapped to an active roster employee |
| What the agent may call | Up to four gateway tools, depending on the agent, with its own per-request limits |
| Whose data a call touches | `access.authorize()`: own record, own address cell, approved cells |
| Which account a call uses | One Composio session per user and tool, pinned to one connected account; OAuth scopes at Google |
| What the model sees | Masked message text, employee ID, policies, the record fields and PTO balance it asks for, its own last reply in a thread, ticket links and approval decisions |

How each connection authenticates:

| Connection | Method |
|---|---|
| Employee, HR admin and `ticket_bot` accounts | OAuth 2.0 through Composio, one sign-in per connection: employees two (read-only and write), the others one |
| Helpdesk to Composio | Project API key |
| Helpdesk to Slack | Bot token, and an app token for Socket Mode |
| Helpdesk to Claude | `ant auth login` or an API key |
| Helpdesk to PostgreSQL | Password for the restricted `helpdesk_app` role |

Employees don't sign in to the helpdesk. Slack authenticates them, and `SLACK_USER_MAP` matches their
Slack ID to an employee.

## Assumptions

Employees may change their own home address without approval; home addresses are
US street addresses (for a PO box or an address outside the US, the helpdesk asks again); each
record sheet holds the employee's row in row 2 with the address in column M; the People team
updates payroll from the address ticket.

Masking is pattern-based and doesn't cover names. The rules and Claude can both be wrong, but a misrouted address change
can still write only the sender's own address.

## Repository structure

| Path | Contents |
|---|---|
| `src/helpdesk/` | `pipeline.py` (request handling), `agent.py`, `approvals.py`, `store.py`, `__main__.py` (CLI) |
| `src/helpdesk/db.py`, `migrations/`, `compose.yaml` | PostgreSQL roles, tables and local server |
| `src/helpdesk/gateway/` | Intake, tool authorization, Composio execution, result check |
| `src/helpdesk/workflows/`, `adapters/` | Address and onboarding workflows; Slack bot |
| `sample-data/` | Roster, policies, mock PTO balances, 100 sample and 40 held-out requests |
| `reports/`, `evidence/` | Generated reports and live-run records |
| `docs/` | Architecture, classification, usage, diagrams, Slack app manifest |
| `scripts/`, `tests/` | Live isolation check, diagram scripts (shared style in `diagram_style.py`); offline tests |
