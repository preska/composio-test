# Security note: Northwind HR and IT helpdesk

How the helpdesk keeps an agent within the requester's own access, based on the code and live-run
evidence in this repository. Run it with test accounts, not real employee data: it hasn't had a
penetration test or formal audit.

## Security review

| Question | How the helpdesk handles it | Limits to know |
|---|---|---|
| **Whose identity does each action run as?** | Never the agent's; it has no identity or credentials. Employees read their record (read-only Google scope) and change their own address (separate write connection) through their own Composio connected accounts. Approved record changes run as the approver, and tickets as the `ticket_bot` service account. No shared admin account reads or changes records. For a title or manager change, the helpdesk also reads that employee's row as the Head of People before approval, to show the current value on the card. Enforced by the gateway in code, by Composio (one tool and one of the user's own accounts per session), and by Google or GitHub. A live [isolation check](evidence/isolation_20261221T034848Z.txt) passed 12 of 12 checks: 2 allowed reads of the employee's own record and 10 refused attempts. | The write and approver connections use Composio's default Sheets scopes, wider than the task; the gateway limits them. `ticket_bot` has GitHub `repo` scope, limited by the gateway to one repository. |
| **Where are tokens and credentials kept?** | Each person signs in through a Composio Connect Link, once per connection: employees twice (read-only and write), the HR admin and `ticket_bot` once. Composio stores and refreshes the OAuth tokens; the helpdesk never sees them and keeps only connected account IDs (`ca_...`). | The Composio project key, Slack tokens and model credential are in a git-ignored `.env`, in plain text. The Composio key can act as any connected user, so protect it most. |
| **What can and can't the agent do?** | Can answer from the HR policies, make up to 3 reads of 7 non-sensitive fields in the requester's own record, read their own PTO balance (mock data), open one IT ticket and hand off to the People team. Each of the HR, IT and general agents holds only some of these tools, for at most 4 model turns. Replies containing personal details, such as an address or account number, are held back. Can't choose its route or identity, read others' records, write any record, run code, or reach pay, bank or access systems. Code authorizes every tool call and checks the final answer before it is sent. | Prompt injection can steer the agent's wording and tool choice within budget, not its identity or reach. The answer check catches unsupported claims, such as a ticket that was never opened, not bad advice. |
| **What requires approval?** | Head of People: manager, title and employment changes, offboarding, leave, requests about other employees. IT Manager: privileged access. Pay and bank changes are never automated. Approve runs only the calls fixed when the card was created: record changes as the approver, tickets as `ticket_bot`. Reject runs nothing. An approver can't approve a change to their own record. Without approval, the helpdesk only changes the requester's own address and opens IT tickets. | Command-line approvals trust the `--as` argument and aren't authenticated. The card doesn't show the ticket's body text. |
| **What gets logged?** | A PostgreSQL database records each request, its classification and route, every model call (purpose, model, size, tools it asked for), every tool call (acting identity, arguments, success, failure or refusal, Composio log ID), every approval decision and every reply. `helpdesk trail <request_id>` prints one request end to end. Each tool call is recorded before it runs, and refused if that record can't be written. The audit log masks token-shaped strings, and addresses, emails, phone and account numbers. The helpdesk's database role can add to the audit log (tool calls, events) but not change or delete it. | The database administrator can still change it, and requests, outcomes and approvals are updated in place. Masking finds known patterns, so other personal details can get through. The requests, outcomes and approvals tables hold unmasked text, kept until you delete it. The local database is unencrypted and uses fixed passwords, reachable from that machine only. |
| **What can reach the database?** | Not the model: it has no SQL and no connection, only the four gateway tools. The helpdesk runs fixed, parameterized statements as `helpdesk_app`, which can't alter tables, delete rows or bypass row security, and has statement, lock and idle timeouts. Only `helpdesk db init` uses the administrator. | One application role serves the gateway, approvals and the CLI. |
| **How does access end when an employee leaves?** | Marking the employee inactive in the roster stops their requests and any call made as them. `helpdesk revoke <employee_id> --yes` deletes their Composio connections. | Both steps are manual. `revoke` asks Composio to revoke the tokens at Google and GitHub; that this happens still needs to be confirmed. `ticket_bot` and the Composio key keep working until rotated. |

## Production reference architecture

A reference design for running an HR and IT helpdesk agent in production at a mid-sized company. It stands
apart from the code in this repository, which is a working demo; the security review above covers the demo.

Four rules shape it:

1. Agents reach models and tools only through a governed path, and every tool call is authorized
   independently of the model.
2. Models come from an approved model set and can be changed. Tools are fixed: they all run through
   Composio, against specific business systems.
3. Each agent has its own guardrail policy, enforced before, during and after it runs by one shared framework.
4. Every agent action is traced end to end, in an audit trail that no part of the application can change.

![Production security architecture. Employees ask for help in chat and sign in through an identity provider. Intake routes each request to an HR, IT or general agent, each with its own guardrail policy, or to a fixed workflow. A shared guardrail framework applies to every agent: threat detection and input screening before execution, execution limits and approval rules during it, and a response check and leak prevention after it. Both reach everything through a security and governance layer with two paths. Model calls go through an LLM gateway to the model set: Claude, GPT, Gemini, Llama or Mistral. Tool calls go through a tool gateway: verified identity, authorization, human approval for sensitive calls, and safe execution. Composio then runs them against the HR system, IT service desk, access management and data sources. Identity and approvals never pass through the agent. An end-to-end audit trail outside the application records every step and feeds a SIEM.](docs/security-architecture.svg)

| Step | What it does |
|---|---|
| 1. People | Employees and approvers sign in to Slack or Teams with SSO. The company directory maps them to employee IDs and removes leavers |
| 2. Intake | Gives each request a trace ID, drops duplicates, then picks an agent or a fixed workflow in code |
| 3. Agents and workflows | Each agent has its own guardrail policy and holds no credentials. Predictable and high-risk tasks use fixed workflows |
| 4. LLM gateway | One interface to every model: masks personal data, picks the model, falls back and sets usage limits |
| 5. Tool gateway | Sets the user from the verified identity, authorizes each call by user, tool and record, and applies limits and timeouts |
| 6. Approval | A named person approves the exact call |
| 7. Composio | One session per user with only the tools needed. It keeps each user's token and runs the call |
| 8. Business systems | Enforce the user's own permissions |
| 9. Guardrail framework | Shared checks before, during and after every agent runs, set by each agent's policy |
| 10. Audit trail and SIEM | Records every agent action end to end; the SIEM raises alerts and supports investigations |
| 11. Platform services | State store with backups, secrets manager, monitoring and alerts, and the evaluation each model must pass |

**Guardrails for every agent**

| Stage | Shared checks | What each agent's policy sets |
|---|---|---|
| Before execution | Verify the user and their access, look for injected instructions, mask personal data, spot sensitive requests | Which users and requests it accepts |
| During execution | Offer only allowed tools, check each action, limit steps, time and cost, ask a person when needed | Its tools, limits, and which actions need approval |
| After execution | Compare claims with what happened, block personal data, check the reply against company policy | What it may disclose, where, and how strict the reply check is |

Set each policy by what the agent could harm:

| Agent | Risk | Example policy |
|---|---|---|
| HR | High: personal data | The employee's own record only; every change approved, except low-risk ones such as a home address; replies with personal data go by direct message |
| IT | Medium: access to systems | Tickets and standard requests; privileged access approved; no HR data |
| General | Low | Published policies only; hands everything else over |

- **Shared code, separate policies.** Agents can tighten the shared checks but not switch them off. Version each
  policy, review changes to it, and test it before release.
- **Threat detection is a warning, not a lock.** Detectors miss attacks and flag harmless messages. Send suspicious
  requests to a person, and rely on authorization to limit the damage. Check content returned by tools too, not
  only the user's message.
- **Use code before a second model.** Check facts, formats and personal data in code. Add a model to judge policy
  or tone only for agents whose risk justifies the cost and delay.
- **If a check fails or can't run,** don't act and don't send the reply: pass the request to a person.
- **One view of all agents.** Monitor blocked requests, refused actions, approvals and held-back replies for each
  agent. A sudden change in any of them deserves an alert.

**Two governed paths**

| | Models | Tools |
|---|---|---|
| Main risk | Personal data leaving, wrong answers, cost | Acting on the wrong record or without permission |
| Control | Masking, approved models, usage limits | Identity, authorization, approval, safe execution |
| Can it be swapped? | Yes, behind one interface | No. Each tool is tied to a business system, its data and its users' sign-ins |
| If it fails | Fall back to another approved model, or hand off to a person | Refuse the call; never retry a write until its result is known |

**The audit trail**

- **One trace per request.** The trace ID follows the request through routing, model calls, decisions,
  approvals, tool calls and results. Composio's log ID for each call is stored with it, so the two records
  can be matched.
- **Outside the application.** Keep it in a separate account or store with its own administrators. The
  application can add entries but not read, change or delete them.
- **Before and after.** Record the intent before a tool runs and the result afterwards. If the intent can't
  be recorded, refuse the call.
- **Safe to keep.** Store masked text and record references, not full HR records or tokens. Set a retention
  period.
- **Business systems keep their own logs.** Send those to the SIEM too where you can, to compare with the
  trail.
- **Useful alerts.** Start with repeated refusals, access to many records, approvals outside working hours
  and tool calls with no matching decision.

**Design points to settle early**

- **Changing models.** Add a model to the set only after it passes your evaluation and its data terms are
  approved. Prompts and routing accuracy differ between models. A fallback model must meet the same bar.
- **Authorization stays in your code.** Composio limits which tools and account a session can use, but not
  whose record a call touches or who must approve it.
- **Credentials.** Only the tool gateway reads the Composio key. It can act as any connected user, so keep
  it out of prompts, logs and agent code.
- **Systems without user sign-in.** Use a narrow service account. Authorization in the tool gateway is then
  the only check on whose data is touched.
- **Relying on Composio.** This is a deliberate choice: one place for sign-ins, tokens and tool execution.
  The cost of leaving is that users would have to reconnect their accounts. Use your own OAuth apps, so the
  consent screens and permissions stay yours.

**When to add more**

| Add | When |
|---|---|
| Composio's [Firewall](https://docs.composio.dev/docs/firewall) | Tools return outside content, such as email or web pages, that could carry injected instructions |
| A separate service for the governance layer | Several agent applications share it, or agents can run code |
| An LLM gateway product | Several teams need shared budgets and model access |
| A policy engine, such as Open Policy Agent or Cedar | People outside the engineering team must own or audit the rules |
| An API gateway and web application firewall | The helpdesk has a public endpoint; Slack Socket Mode doesn't |
| A dedicated message queue | A database table can't keep up with requests |
| Composio [in your cloud](https://docs.composio.dev/docs/deployment/byoc) | Data residency or contracts require it (Enterprise plan) |

**Composio references:** [sessions](https://docs.composio.dev/reference/api-reference/tool-router),
[token custody](https://docs.composio.dev/docs/security/token-custody) and
[per-action permissions](https://docs.composio.dev/docs/governance/action-permissions).

## Questions for Northwind before rollout

| Area | Question |
|---|---|
| Identity | Which identity provider and HR system are the sources of truth, and can they send leaver events? What maps Slack users to employee IDs? |
| Identity model | Should actions keep running as each employee, or as a narrower service identity? |
| Least privilege | Can the Google OAuth app be Internal to your Workspace? Can the HR system restrict an employee to editing their own address? |
| Approvals | Which further actions need approval, and who approves when an approver is away or is the subject? |
| Logging | How long may logs with personal data be kept, where, and in which logging platform? |
| Model and data | Which model providers are approved, directly or through your cloud? Is zero data retention required? |
| Tools | Which HR and IT systems must the helpdesk reach, does Composio support each one, and can each act as the individual user? |
| Credentials | Which secret manager should hold the Composio, Slack and model keys? |
| Reliability | How long can the helpdesk be unavailable, and how much recent data can be lost? What volume should it handle at peak? |
| Operations | Which ticketing system replaces GitHub, and who owns the helpdesk and incident response? |
