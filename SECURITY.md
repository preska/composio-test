# Security note: Northwind HR and IT helpdesk

Based on the code and live-run evidence in this repository; no penetration test or formal audit
has been performed. The prototype is fit for evaluation with test accounts, not real employee data.

## Security review

| Question | How the prototype handles it | Gaps and production needs |
|---|---|---|
| **Whose identity does each action run as?** | Never the agent's; it has no identity or credentials. Employees read their record (read-only Google scope) and change their own address (separate write connection) through their own Composio connected accounts. Approved record changes run as the approver, and tickets as the `ticket_bot` service account. No shared admin account reads or changes records. Enforced by the gateway in code, by Composio (one tool and one of the user's own accounts per session), and by Google or GitHub. A live [isolation check](evidence/isolation_20261221T034848Z.txt) passed 12 of 12 checks: 2 allowed reads of the employee's own record and 10 refused attempts. | The write and approver connections use Composio's default Sheets scopes, wider than the task; the gateway limits them. `ticket_bot` has GitHub `repo` scope, limited by the gateway to one repository. |
| **Where are tokens and credentials kept?** | Each person signs in through a Composio Connect Link, once per connection: employees twice (read-only and write), the HR admin and `ticket_bot` once. Composio stores and refreshes the OAuth tokens; the helpdesk never sees them and keeps only connected account IDs (`ca_...`). | The Composio project key, Slack tokens and model credential are in a git-ignored `.env`, unencrypted and not rotated. The Composio key can act as any connected user. Composio's token storage controls require validation. Production: a secret manager with rotation. |
| **What can and can't the agent do?** | Can answer from the HR policies, make up to 3 reads of 7 non-sensitive fields in the requester's own record, open one IT ticket and hand off to the People team. Tools are offered for at most 4 model turns. Can't choose its route or identity, read others' records, write any record, run code, or reach pay, bank or access systems. Code authorizes every tool call and checks the final answer before it is sent. | Prompt injection can steer the agent's wording and tool choice within budget, not its identity or reach. The answer check catches unsupported claims, such as a ticket that was never opened, not bad advice. |
| **What requires approval?** | Head of People: manager, title and employment changes, offboarding, leave, requests about other employees. IT Manager: privileged access. Pay and bank changes are never automated. Approve runs only the calls fixed when the card was created: record changes as the approver, tickets as `ticket_bot`. Reject runs nothing. An approver can't approve a change to their own record. Without approval, the helpdesk only changes the requester's own address and opens IT tickets. | Command-line approvals trust the `--as` argument and aren't authenticated. The card doesn't show the ticket's body text. No delegation or timeout for absent approvers. Several instances at once are untried. |
| **What gets logged?** | A PostgreSQL database records each request, its classification and route, every tool call (acting identity, arguments, success, failure or refusal, Composio log ID), every approval decision and every reply. `helpdesk trail <request_id>` prints one request end to end. Token-shaped strings are masked in event details and error messages. The helpdesk's database role can add to the audit log (tool calls, events) but not change or delete it. | The database administrator can still change it, and requests, outcomes and approvals are updated in place. Message text is unmasked. No retention policy, export, monitoring or alerting. The local database is unencrypted and uses fixed passwords, reachable from that machine only. |
| **What can reach the database?** | Not the model: it has no SQL and no connection, only three gateway tools. The helpdesk runs fixed, parameterized statements as `helpdesk_app`, which can't alter tables, delete rows or bypass row security, and has statement, lock and idle timeouts. Only `helpdesk db init` uses the administrator. | One application role serves the gateway, approvals and the CLI. Single company, so there is no row-level security; add it before serving more than one. |
| **How does access end when an employee leaves?** | Marking the employee inactive in the roster stops their requests and any call made as them. `helpdesk revoke <employee_id> --yes` deletes their Composio connections. | Both steps are manual. `revoke` asks Composio to revoke the tokens at Google and GitHub; that this happens still needs to be confirmed. `ticket_bot` and the Composio key keep working until rotated. Production: automatic revocation on leaver events. |

## Hosted on Amazon Bedrock AgentCore

What changes when the helpdesk runs from [`deploy/agentcore/`](deploy/agentcore/README.md). Based
on the code and the CloudFormation template.

| Area | Change | Gaps and production needs |
|---|---|---|
| Identity | A public HTTPS endpoint replaces Socket Mode. Slack's signature is checked there and again in the runtime, so permission to invoke the runtime isn't enough to act as an employee. | Anyone allowed `InvokeAgentRuntimeCommand` can read the database and approve as anyone. No WAF or rate limit on the endpoint. |
| Credentials | Keys are in Secrets Manager; the model and the database use the runtime's IAM role, so there is no database password to leak. The public function can read only the Slack signing secret. RDS keeps and rotates the administrator's password, which only the migration function reads. | The Slack and Composio keys aren't rotated. A new value is used once the session restarts. |
| Network | The database has no public address and accepts connections only from the helpdesk, over TLS with the server's certificate verified. | Outbound traffic from the runtime isn't restricted. No VPC flow logs. |
| Data | The database is encrypted, with daily backups (kept 7 days by default) and a final snapshot if the stack is deleted. Queued requests hold message text for up to 1 day, failed ones for 14 days. | No retention policy for the audit log. No alarm on failed requests. |

## Questions for Northwind before rollout

| Area | Question |
|---|---|
| Identity | Which identity provider and HR system are the sources of truth, and can they send leaver events? What maps Slack users to employee IDs? |
| Identity model | Should actions keep running as each employee, or as a narrower service identity? |
| Least privilege | Can the Google OAuth app be Internal to your Workspace? Can the HR system restrict an employee to editing their own address? |
| Approvals | Which further actions need approval, and who approves when an approver is away or is the subject? |
| Logging | How long may logs with personal data be kept, where, and in which logging platform? |
| Model and data | Claude API or your cloud (Bedrock, Vertex AI)? Is zero data retention required? |
| Credentials | Which secret manager should hold the Composio, Slack and model keys? |
| Operations | Which ticketing system replaces GitHub, and who owns the helpdesk and incident response? |
