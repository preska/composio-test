# Architecture

The diagram, request flow and design decisions are in the
[main README](../README.md#3-solution-architecture). This page has the detail behind them.

## Components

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

◐ partially implemented; also marked in the diagram.

## How requests are routed

Keyword rules and the model classify each request separately. If either
marks it sensitive, the sender can't be verified, or the model classifier is unavailable, the
request goes to human review. The fixed workflow runs only when both say `address_change`. Anything
else, including non-sensitive requests the classifiers disagree on, goes to the agent, which can only
answer, read the requester's own record, open an IT ticket or hand off.

## Database

What can reach the database is in [`SECURITY.md`](../SECURITY.md#security-review).

| Practice | How |
|---|---|
| Least privilege | `helpdesk_app` runs the helpdesk: no DDL, no deletes. A separate administrator owns the tables and is used only by `db init`. `helpdesk_auditor` is read-only |
| Append-only audit log | The `audit` schema (tool calls, events) accepts inserts only from the helpdesk. The gateway writes it, never the model. A tool call is recorded before it runs and again with its result; personal details are masked |
| Separate schemas | `helpdesk` (working state), `audit`, `cache` (model responses). Replays and the demo use databases of their own |
| Safe under races | An approval is claimed in one atomic update, so two clicks can't run it twice. Queued Slack requests carry an idempotency key |
| Limits | Statement timeout 5 s, lock timeout 2 s, idle transaction timeout 30 s |
| Connections | A small pool that replaces dropped connections. On AWS: TLS with the server verified, IAM sign-in, no stored password |

## Trust boundaries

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

## Assumptions

Employees may change their own home address without approval; home addresses are
US street addresses (for a PO box or an address outside the US, the helpdesk asks again); each
record sheet holds the employee's row in row 2 with the address in column M; the People team
updates payroll from the address ticket.

Masking is pattern-based. The two classifiers can make the same mistake, but a misrouted address change
can still write only the sender's own address.

## Repository structure

| Path | Contents |
|---|---|
| `src/helpdesk/` | `pipeline.py` (request handling), `agent.py`, `approvals.py`, `store.py`, `__main__.py` (CLI) |
| `src/helpdesk/db.py`, `migrations/`, `compose.yaml` | PostgreSQL roles, tables and local server |
| `src/helpdesk/gateway/` | Intake, tool authorization, Composio execution, result check |
| `src/helpdesk/workflows/`, `adapters/` | Address-change workflow; Slack bot |
| `sample-data/` | Roster, policies, 100 sample and 40 held-out requests |
| `reports/`, `evidence/` | Generated reports and live-run records |
| `docs/` | Architecture, usage, Slack app manifest |
| `scripts/`, `tests/` | Live isolation check, diagram scripts; offline tests |
| `deploy/agentcore/` | Hosting on Amazon Bedrock AgentCore: step-by-step guide, demo script, image, stack |
