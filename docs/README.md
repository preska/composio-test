# About this project

The overview, architecture and setup are in the [main README](../README.md).

| Document | Contents |
|---|---|
| [Architecture](architecture.md) | Components mapped to code, routing, database, trust boundaries |
| [Classification](classification.md) | How requests reach the HR, IT or General agent; what is mocked |
| [Usage](usage.md) | All commands, configuration, troubleshooting |
| [Results](../reports/README.md) | Accuracy, latency, cost and live runs |
| [Security](../SECURITY.md) | How each control works, its limits, and a production reference architecture |
| [Evidence](../evidence/README.md) | Records of real runs |
| [Slack manifest](slack-manifest.yaml) | The Slack app definition |

## Hosting on AWS

The [`aws-hosting`](https://github.com/preska/composio-test/tree/aws-hosting) branch runs the same
helpdesk on Amazon Bedrock AgentCore, with its database on Amazon RDS in private subnets.

## How AI tools were used

Claude Code wrote and ran the code; I made the design decisions and checked the results. The
Composio skill reviewed the integration against current docs and found the sandbox still
enabled (now off); the Claude API skill guided the model integration. Verification (offline tests,
labelled and held-out sets, the live isolation check, a live run of every route) caught an
isolation check passing for the wrong reason, write scopes on the read-only connection, the open
sandbox, and a resumed agent that ignored the approver; all were fixed and re-verified.
