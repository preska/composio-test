# Security note: Northwind HR and IT helpdesk

How the helpdesk keeps an agent within the requester's own access, based on the code and live-run
evidence in this repository. Run it with test accounts, not real employee data: it hasn't had a
penetration test or formal audit.

## Security review

| Question | How the helpdesk handles it | Limits to know |
|---|---|---|
| **Whose identity does each action run as?** | Never the agent's; it has no identity or credentials. Employees read their record (read-only Google scope) and change their own address (separate write connection) through their own Composio connected accounts. Approved record changes run as the approver, and tickets as the `ticket_bot` service account. No shared admin account reads or changes records. Enforced by the gateway in code, by Composio (one tool and one of the user's own accounts per session), and by Google or GitHub. A live [isolation check](evidence/isolation_20261221T034848Z.txt) passed 12 of 12 checks: 2 allowed reads of the employee's own record and 10 refused attempts. | The write and approver connections use Composio's default Sheets scopes, wider than the task; the gateway limits them. `ticket_bot` has GitHub `repo` scope, limited by the gateway to one repository. |
| **Where are tokens and credentials kept?** | Each person signs in through a Composio Connect Link, once per connection: employees twice (read-only and write), the HR admin and `ticket_bot` once. Composio stores and refreshes the OAuth tokens; the helpdesk never sees them and keeps only connected account IDs (`ca_...`). | The Composio project key, Slack tokens and model credential are in a git-ignored `.env`, in plain text. The Composio key can act as any connected user, so protect it most. |
| **What can and can't the agent do?** | Can answer from the HR policies, make up to 3 reads of 7 non-sensitive fields in the requester's own record, open one IT ticket and hand off to the People team. Tools are offered for at most 4 model turns. Can't choose its route or identity, read others' records, write any record, run code, or reach pay, bank or access systems. Code authorizes every tool call and checks the final answer before it is sent. | Prompt injection can steer the agent's wording and tool choice within budget, not its identity or reach. The answer check catches unsupported claims, such as a ticket that was never opened, not bad advice. |
| **What requires approval?** | Head of People: manager, title and employment changes, offboarding, leave, requests about other employees. IT Manager: privileged access. Pay and bank changes are never automated. Approve runs only the calls fixed when the card was created: record changes as the approver, tickets as `ticket_bot`. Reject runs nothing. An approver can't approve a change to their own record. Without approval, the helpdesk only changes the requester's own address and opens IT tickets. | Command-line approvals trust the `--as` argument and aren't authenticated. The card doesn't show the ticket's body text. |
| **What gets logged?** | A PostgreSQL database records each request, its classification and route, every tool call (acting identity, arguments, success, failure or refusal, Composio log ID; an entry is written before each allowed call runs), every approval decision and every reply. `helpdesk trail <request_id>` prints one request end to end. Token-shaped strings and common personal details (addresses, emails, phone, ID and account numbers) are masked in the audit log. The helpdesk's database role can add to the audit log (tool calls, events) but not change or delete it. | The database administrator can still change it, and requests, outcomes and approvals are updated in place. The request, outcome and approval tables aren't masked and are kept until you delete them. Masking is pattern-based and doesn't cover names. The local database is unencrypted and uses fixed passwords, reachable from that machine only. |
| **What can reach the database?** | Not the model: it has no SQL and no connection, only three gateway tools. The helpdesk runs fixed, parameterized statements as `helpdesk_app`, which can't alter tables, delete rows or bypass row security, and has statement, lock and idle timeouts. Only `helpdesk db init` uses the administrator. | One application role serves the gateway, approvals and the CLI. |
| **How does access end when an employee leaves?** | Marking the employee inactive in the roster stops their requests and any call made as them. `helpdesk revoke <employee_id> --yes` deletes their Composio connections. | Both steps are manual. `revoke` asks Composio to revoke the tokens at Google and GitHub; that this happens still needs to be confirmed. `ticket_bot` and the Composio key keep working until rotated. |

## Production reference architecture

A target design for running an agent like this in an enterprise, with Composio as the infrastructure
layer between the agent and business systems. It is not what this repository runs today; the last
column shows the difference.

![Production security architecture: employees and approvers sign in through an identity provider and reach an API gateway; a policy gateway sits between the agent, Claude, the approval service and Composio; Composio applies the session policy and firewall checks, then runs each call with the user's token from its vault against the HR system, IT service desk or access management; secrets, an append-only audit log and a SIEM support every step.](docs/security-architecture.svg)

| Step | Production control | This demo |
|---|---|---|
| 1. Request | Employees and approvers sign in with SSO and MFA | Slack accounts mapped to employees by hand |
| 2. Entry | API gateway verifies the sender and limits traffic; leaver events end access | HTTPS endpoint that checks Slack's signature; no web application firewall; leavers are marked by hand |
| 3. Policy | Code sets the identity and route, masks personal data and authorizes every call; the agent runs isolated | Built, but the agent shares a process with the gateway, and masking is pattern-based |
| 4. Approval | A named person approves the exact calls | Built, in Slack |
| 5. Composio | One user and a fixed tool list per session, encrypted token vault, content checks, execution logs; hosted in your cloud | Per-user sessions and token vault on Composio Cloud; Firewall not used |
| 6. Business systems | Each system also enforces the user's own permissions | Google Sheets and GitHub |
| 7. Operations | Managed secrets, append-only audit log, SIEM alerts | Append-only audit log and Secrets Manager; no alerts |

Composio's documentation covers [token custody](https://docs.composio.dev/docs/security/token-custody),
[per-action permissions](https://docs.composio.dev/docs/governance/action-permissions),
[Firewall](https://docs.composio.dev/docs/firewall) and
[hosting in your cloud](https://docs.composio.dev/docs/deployment/byoc). Hosting in your cloud needs the
Enterprise plan, and Firewall's built-in checks are experimental, so don't rely on them alone.

## Hosted on Amazon Bedrock AgentCore

What changes when the helpdesk runs from [`deploy/agentcore/`](deploy/agentcore/README.md). Based
on the code and the CloudFormation template.

| Area | Change | Limits to know |
|---|---|---|
| Identity | A public HTTPS endpoint replaces Socket Mode. Slack's signature is checked there and again in the runtime, so permission to invoke the runtime isn't enough to act as an employee. | Anyone allowed `InvokeAgentRuntimeCommand` can read the database and approve as anyone. The endpoint has no WAF or rate limit. |
| Credentials | Keys are in Secrets Manager; the model and the database use the runtime's IAM role, so there is no database password to leak. The public function can read only the Slack signing secret. RDS keeps and rotates the administrator's password, which only the migration function reads. | You rotate the Slack and Composio keys yourself; a new value is used once the session restarts. |
| Network | The database has no public address and accepts connections only from the helpdesk, over TLS with the server's certificate verified. | Outbound traffic from the runtime isn't restricted. |
| Data | The database is encrypted, with daily backups (kept 7 days by default) and a final snapshot if the stack is deleted. Queued requests hold message text for up to 1 day, failed ones for 14 days. | The audit log is kept until you delete it. `manage.py failed` shows failed requests; nothing alerts you to them. |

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
