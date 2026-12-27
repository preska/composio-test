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

The [`aws-hosting`](https://github.com/preska/composio-test/tree/aws-hosting) branch runs an
earlier version of the helpdesk, before rules-first classification and separate agents, on Amazon
Bedrock AgentCore, with its database on Amazon RDS in private subnets.
