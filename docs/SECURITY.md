# Security review: Northwind helpdesk

**Identity.** Every tool call runs under one Composio user ID. There is no shared admin identity.

| Action | Runs as | Allowed target |
|---|---|---|
| Read own record, change own address | The requesting employee | Their own record sheet; writes limited to the address cell |
| Approved manager or title change | The approver (Head of People) | The single master-sheet cell shown in the approval |
| Tickets | `ticket_bot` (GitHub, `repo` scope) | One configured repository |

In the [isolation check](../evidence/), Google rejected cross-employee reads (`403`), and Composio refused to attach one employee's connection to another's session.

**Tokens.**
- **Google and GitHub OAuth tokens** stay in Composio. Our code never receives them.
- **The Composio project key and the Slack tokens** sit in a git-ignored `.env` (production: a
  secret manager). The Composio key can act as any project user, so it's the most sensitive.
- **The model runs locally**, so no message text goes to a model provider.

**Agent.**
- **It sees only non-sensitive requests.** It can answer from the policies, read the
  requester's own record, open an IT ticket, and hand off to the People team.
- **It can't** write records, read other employees' records, or touch pay, bank details or
  access. Those calls aren't among its tools, or the gateway refuses them.
- **Its structured result is checked.** Code rejects false action claims and numbers not in
  the policies, and never sends a rejected reply.
- **Tested live:** an injected instruction made it try to read Employee B's record; the
  gateway refused.

**Approvals.**
- **Head of People:** manager, title and employment changes, offboarding, leave, and other
  employees' records.
- **IT Manager:** admin, production, payroll-system and identity access.
- **Never executed:** pay and bank changes. Bank-change requests are flagged as possible fraud.
- **One named approver per item**, never for their own record. Approval runs exactly the calls
  shown, after re-checking the target row. In Slack, the HR admin's click on an IT item was
  refused.

**Logging.** A local SQLite database records every request and its sender, both
classifications, the route, every tool call (identity, arguments, mode, result, including
refusals), every approval decision and who made it, and every reply. Personal details go by
direct message, never in channels or tickets.

**Offboarding.**
1. The Head of People approves the offboarding. An IT ticket is filed to remove access by
   6 PM local time on the last day.
2. Once the roster marks the person inactive, the helpdesk refuses their requests, and the
   gateway refuses calls made as them.
3. `helpdesk revoke <id> --yes` deletes their Composio connections, with revoke-on-delete. We
   haven't confirmed that this also revokes the tokens at Google and GitHub.
4. Suspending their Google and Slack accounts ends access at the source.

Steps 2 and 3 are manual today.

**Known gaps.**
- The audit log is unencrypted.
- Read-only access comes from tool filtering, not OAuth scopes. Composio's shared Google app
  couldn't grant `spreadsheets.readonly`.
- There is no backup approver.

**Questions for Northwind before rollout**
1. Which HR system is the source of truth? Can it send status changes, so access ends
   automatically?
2. Which system maps Slack users to employee IDs?
3. Will you register a Northwind Google OAuth app, so employees get true read-only scopes?
4. Who approves when an approver is away, or is the subject of the request?
5. How long may logs containing personal data be kept, and where?
6. Must the model stay on your hardware, or is a hosted model under a data-processing
   agreement acceptable?
7. Which private ticketing system should replace the test GitHub repository?
