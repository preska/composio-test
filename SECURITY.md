# Security review: Northwind helpdesk

**Whose identity each action runs as.** Every tool call executes in a Composio session for
the `user_id` of a real person (the employee ID) or `ticket_bot`, on that user's own
connected account. There is no shared admin account.

| Action | Runs as | Allowed target |
|---|---|---|
| Read own record | The requesting employee; read-only auth config (`spreadsheets.readonly`) | Their own record sheet |
| Change own address | The requesting employee; separate write auth config | Their own address cell only |
| Approved manager or title change | The approver (Head of People) | The single master-sheet cell shown in the approval |
| Tickets | `ticket_bot` (GitHub, `repo` scope) | One configured repository |

In the live [isolation check](evidence/isolation_20261219T231621Z.txt) (10/10), Google
refused cross-employee reads (`403`) and writes made with an employee's read-only token, and
Composio refused to attach one employee's connected account to another's session.

**Where tokens are kept.**
- Google and GitHub OAuth tokens stay in Composio. Our code never receives them.
- The Composio project key and Slack tokens are in a git-ignored `.env` (in production, a
  secret manager). The Composio key can act as any project user, so it's the most sensitive.
- The model runs locally, so no message text goes to a model provider.

**What the agent can and can't do.** The route is chosen by code, not the agent: sensitive
requests go to human review and address changes to the fixed workflow, and neither reaches
the model before a decision. The agent runs only on the agent route, and only through the
gateway: it has no model client, tools or credentials of its own.
- It can answer from the policies, read one field of the requester's own record, open an IT
  ticket, and hand off to the People team. No tool it holds writes a record.
- It can't read other employees' records, or touch pay, bank details or access. Other tools
  aren't offered; a call to one is refused and logged. Its reads use a read-only token.
- It writes no ticket text: it picks a category and code builds the ticket. Each request
  allows at most 3 record reads, 1 ticket, 1 hand-off and 4 model turns with tools.
- The gateway checks its structured result and never sends a rejected reply; the question
  goes to the People team instead. In a live test, an injected instruction made it try to
  read another employee's record, and the gateway refused.

**What needs approval.**
- Head of People: manager, title and employment changes, offboarding, leave, and other
  employees' records.
- IT Manager: admin, production, payroll-system and identity access.
- Pay and bank changes are never executed automatically; bank-change requests are flagged as
  possible fraud.
- Each item has one named approver, who can't approve changes to their own record. Approval
  runs exactly the calls shown. Clicks by anyone else are refused and logged.

**What gets logged.** A local SQLite database records each request and its sender, both
classifications, the route, every tool call (identity, arguments, mode, result, Composio log
ID, refusals), each approval decision and who made it, and every reply. Personal details go by direct
message, never in channels or tickets.

**How access ends when an employee leaves.**
1. The Head of People approves the offboarding, and an IT ticket is filed to remove access by
   6 PM local time on the last day.
2. Once the roster marks them inactive, the helpdesk refuses their requests and the gateway
   refuses calls made as them.
3. `helpdesk revoke <id> --yes` deletes their Composio connected accounts with revoke-on-delete. We
   haven't confirmed this also revokes the tokens at Google and GitHub.
4. Suspending their Google and Slack accounts ends access at the source.

Steps 2 and 3 are manual today.

**Known gaps.** Approved changes run on the HR admin's connected account, which has default
Sheets scopes, so the gateway and the one-tool session are the only limits on it. Approval
decisions are serialised in-process, so running a second instance could execute an approval
twice. Prompt injection is limited, not prevented: it can steer the agent's wording, but not its
identity or what it can reach.

**Questions for Northwind before rollout**
1. Which HR system is the source of truth, and can it send status changes so access ends
   automatically?
2. Which system maps Slack users to employee IDs?
3. Can our Google OAuth app be registered as Internal in your Workspace? Does your HR system
   have an API that limits an employee to editing their own address?
4. Who approves when an approver is away, or is the subject of the request?
5. How long may logs containing personal data be kept, and where?
6. Must the model run on your hardware, or is a hosted model under a data-processing
   agreement acceptable?
7. Which private ticketing system should replace the test GitHub repository?
