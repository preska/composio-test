# Security note: Northwind HR and IT helpdesk

Based on the code and live-run evidence in this repository; no penetration test or formal audit
has been performed. The prototype is fit for evaluation with test accounts, not real employee data.

## 1. Whose identity does each action run as?

The agent has none of its own. Every tool call runs as a named person through their own Composio
connected account. There is no shared admin account.

| Action | Runs as | Permission |
|---|---|---|
| Read own record | The employee | Read-only Google scope; own record sheet only |
| Change own address | The employee | Separate write connection; own address cell only |
| Approved record change | The approver (Head of People) | Only the cells shown on the approval card |
| Open a ticket | `ticket_bot` service account | GitHub `repo` scope; one configured repository |

Permissions are enforced by the gateway in code, by Composio (one tool and one of the user's own
accounts per session), and by Google or GitHub. A live
[isolation check](evidence/isolation_20261220T032452Z.txt) refused 12 of 12 cross-user attempts.

## 2. Where are tokens and credentials kept?

Each person signs in once through a Composio Connect Link. Composio stores and refreshes the
OAuth tokens; the helpdesk never sees them and keeps only connected account IDs.

The Composio project key, Slack tokens and model credential are in a git-ignored `.env` file,
unencrypted and not rotated. The Composio key can act as any connected user, so it is the most
sensitive secret. Composio's token storage controls require validation. **Production:** a secret
manager with rotation.

## 3. What can and can't the agent do?

It can answer from the HR policies, read 3 non-sensitive fields of the requester's own record,
open one IT ticket, and hand off to the People team, within 4 model turns.

It can't choose its route or identity, read others' records, write any record, run code, or reach
pay, bank or access systems. Code checks every tool call and the final answer. Prompt injection
can steer the agent's wording, not its identity or reach.

## 4. What requires approval?

The Head of People approves manager, title and employment changes, offboarding, leave, and
requests about other employees; the IT Manager approves privileged access. Pay and bank changes
are never automated.

Approve runs exactly the calls on the card, as the named approver; reject runs nothing. Without
approval, the helpdesk only changes the requester's own address and opens IT tickets. **Gaps:**
command-line approvals trust the `--as` argument; there is no delegation for absent approvers.

## 5. What gets logged?

A local SQLite database records each request, its route, every tool call (acting identity,
arguments, result, refusal, Composio log ID), every approval decision and every reply.
`helpdesk trail <request_id>` prints one request end to end. **Gaps:** the file is owner-only but
unencrypted, holds message text unmasked, has no retention policy, and there is no alerting.

## 6. How does access end when an employee leaves?

Marking the employee inactive in the roster stops their requests and any call made as them.
`helpdesk revoke <employee_id> --yes` deletes their Composio connections; whether that revokes
the tokens at Google and GitHub requires validation. Both steps are manual. `ticket_bot` and the
Composio key keep working until rotated. **Production:** automatic revocation on leaver events.

## Questions for Northwind before rollout

1. Which identity provider and HR system are the sources of truth, and can they send leaver events?
2. Should actions run as each employee or as a narrower service identity?
3. Can the HR system limit an employee to editing their own address?
4. Which further actions need approval, and who approves when an approver is absent?
5. How long may logs with personal data be kept, and where?
6. Should the model run on the Claude API or in your cloud, and is zero data retention required?
7. Which secret manager and ticketing system should replace `.env` and the test repository?
8. Who owns the helpdesk, its Composio project and incident response?
