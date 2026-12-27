# Architecture

![As-is architecture: Slack adapter, helpdesk, agent and gateway in one Python process, on your machine or on Amazon Bedrock AgentCore; the model is called on the Claude API or Amazon Bedrock; the gateway routes each request, authorizes every model and tool call, and executes tools through Composio sessions that hold each user's OAuth tokens for Google Sheets and GitHub; approvers decide sensitive requests in Slack; every step is written to PostgreSQL, where the audit log is append-only.](architecture.svg)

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
| Append-only audit log | The `audit` schema (tool calls, events) accepts inserts only from the helpdesk. The gateway writes it, never the model |
| Separate schemas | `helpdesk` (working state), `audit`, `cache` (model responses). Replays and the demo use databases of their own |
| Safe under races | An approval is claimed in one atomic update, so two clicks can't run it twice. Queued Slack requests carry an idempotency key |
| Limits | Statement timeout 5 s, lock timeout 2 s, idle transaction timeout 30 s |
| Connections | A small pool that replaces dropped connections. On AWS: TLS with the server verified, IAM sign-in, no stored password |

## Key design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Route in code before the agent runs | The agent can't choose its own route or approve a sensitive change | One classification call per request |
| Two classifiers, no confidence score | A model's self-reported confidence isn't calibrated; agreement between two methods can be checked | Some harmless questions go to review |
| One gateway in front of model and tools | Authorization rules sit in one place and are tested there | One component to harden |
| One Composio session per identity and tool, pinned, sandbox off | Composio also enforces the allowlist and account ownership | Sessions persist after a restart |
| Read-only OAuth for employee reads | Google itself refuses writes | Two connections per employee |
| Claude Haiku behind one model client | Lowest cost; provider swappable | Masked text leaves the helpdesk |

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

## Limits and assumptions

- Address changes update the employee's record sheet and approved changes update the master sheet. The two sheets aren't synced.
- The two classifiers can make the same mistake. A misrouted address change can still write only the sender's own address.
- One process handles requests one at a time, in order. Masking is pattern-based. The test sets are small and synthetic.

Assumptions: employees may change their own home address without approval; home addresses are
US street addresses (for a PO box or an address outside the US, the helpdesk asks again); each
record sheet holds the employee's row in row 2 with the address in column M; the People team
updates payroll from the address ticket.

## Security in short

[`SECURITY.md`](../SECURITY.md) explains on one page how each control works, its limits (including prompt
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

## Repository structure

| Path | Contents |
|---|---|
| `src/helpdesk/` | `pipeline.py` (request handling), `agent.py`, `approvals.py`, `store.py`, `__main__.py` (CLI) |
| `src/helpdesk/db.py`, `migrations/`, `compose.yaml` | PostgreSQL roles, tables and local server |
| `src/helpdesk/gateway/` | Intake, tool authorization, Composio execution, result check |
| `src/helpdesk/workflows/`, `adapters/` | Address-change workflow; Slack bot |
| `sample-data/` | Roster, policies, 100 sample and 40 held-out requests |
| `reports/`, `evidence/` | Generated reports and live-run records |
| `docs/` | Overview, architecture, usage, Slack app manifest |
| `scripts/`, `tests/` | Live isolation check, diagram script; offline tests |
| `deploy/agentcore/` | Hosting on Amazon Bedrock AgentCore: step-by-step guide, demo script, image, stack |
