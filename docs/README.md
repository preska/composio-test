# About this project

The overview, architecture and setup are in the [main README](../README.md).

| Document | Contents |
|---|---|
| [Architecture](architecture.md) | Components mapped to code, routing, database, trust boundaries |
| [Usage](usage.md) | All commands, configuration, troubleshooting |
| [Results](../reports/README.md) | Accuracy, latency, cost and live runs |
| [Security](../SECURITY.md) | How each control works, its limits, and a production reference architecture |
| [Evidence](../evidence/README.md) | Records of real runs |
| [AWS deployment guide](../deploy/agentcore/README.md) | Hosting on Amazon Bedrock AgentCore, with a demo script |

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
