# About the helpdesk

A Slack helpdesk prototype for HR and IT requests at Northwind, a fictional company. Application
code routes each request: a fixed workflow changes home addresses, an agent on Claude Haiku handles
routine questions and IT tickets, and sensitive changes wait for a named approver. Every tool call
runs through [Composio](https://docs.composio.dev) under a named identity: the employee who asked,
the approver, or the ticket service account.

| Document | Contents |
|---|---|
| [Architecture](architecture.md) | Diagram, components, routing, database, trust boundaries |
| [Usage](usage.md) | All commands, configuration, troubleshooting |
| [Results](../reports/README.md) | Accuracy, latency, cost and live runs |
| [Security](../SECURITY.md) | How each control works, its limits, and questions for Northwind |
| [Evidence](../evidence/README.md) | Records of real runs |
| [AWS deployment guide](../deploy/agentcore/README.md) | Hosting on Amazon Bedrock AgentCore, with a demo script |

Setup, the run commands, the main design decisions and known limits are in the
[main README](../README.md).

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

## Hosting on AWS

[Deploy the helpdesk to your AWS account](../deploy/agentcore/README.md) is the step-by-step guide. The
helpdesk code is the same; the model runs on Bedrock, secrets are in Secrets Manager, the database is
Amazon RDS for PostgreSQL, and Slack connects over HTTPS instead of Socket Mode.
[How it works](../deploy/agentcore/README.md#how-it-works) has the diagram and the reason for each choice.

## How AI tools were used

Claude Code wrote and ran the code; I made the design decisions and checked the results. The
Composio skill reviewed the integration against current docs and found the sandbox still
enabled (now off); the Claude API skill guided the model integration. Verification (offline tests,
labelled and held-out sets, the live isolation check, a live run of every route) caught an
isolation check passing for the wrong reason, write scopes on the read-only connection, the open
sandbox, and a resumed agent that ignored the approver; all were fixed and re-verified.
