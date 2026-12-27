# Security note: Northwind HR and IT helpdesk

How the helpdesk keeps an agent within the requester's own access, based on the code and live-run
evidence in this repository. Run it with test accounts, not real employee data: it hasn't had a
penetration test or formal audit.

## Security review

**Whose identity does each action run as?**
- Employees read their record and change their own address through their own Composio connections.
- Approved record changes run as the approver. Tickets are opened by a shared service account, `ticket_bot`.
- The agent has no identity or credentials. The gateway, Composio and Google each enforce access; a live
  [isolation check](evidence/isolation_20261221T034848Z.txt) passed 12 of 12.
- The write, approver and ticket connections have wider Google and GitHub permissions than they need; the gateway
  narrows them in code.

**Where are tokens kept?**
- Composio stores and refreshes the OAuth tokens. The helpdesk keeps only connected account IDs.
- The Composio key, Slack tokens and any Claude API key are in a git-ignored `.env`, in plain text. The Composio key
  can act as any connected user, so protect it most.

**What can and can't the agent do?**
- **Can:** answer from HR policies, read 7 non-sensitive fields of the requester's own record and their PTO balance
  (mock data), open one IT ticket, and hand off to the People team.
- **Can't:** choose its route or identity, read others' records, change any record, run code, or reach pay, bank or
  access systems.
- Code authorizes every tool call and checks the answer. Prompt injection can still affect wording and tool choice,
  and the checks don't catch bad advice.

**What needs approval?**
- **Head of People:** manager, title and employment changes, offboarding, leave, and requests about other employees.
- **IT Manager:** privileged access.
- Approving runs only the calls fixed when the request was made; rejecting runs nothing. Nobody can approve a change
  to their own record. Pay and bank changes are never automated.
- Command-line approvals trust the name given in `--as`; they aren't authenticated.

**What gets logged?**
- Who asked, the route, every model and tool call, who approved, and the result. `helpdesk trail <request_id>` shows
  one request end to end.
- The helpdesk can add to the audit log but not change or delete it. A database administrator still can.
- The audit log masks common personal details. The request, outcome and approval tables don't, and are kept until
  deleted.

**How does access end when an employee leaves?**
- Mark them inactive in the roster file and restart the bot, then run `helpdesk revoke <employee_id> --yes` to delete
  their Composio connections. Both steps are manual.
- Composio cancels the Google and GitHub tokens in the background, without a guarantee. Check the result in its
  dashboard.

## Production reference architecture

What I'd recommend for production. It goes beyond this demo, which the review above covers. Numbers match the diagram.

![Production security architecture. Employees ask for help in chat and sign in through an identity provider. Intake routes each request to an HR, IT or general agent, or to a fixed workflow. Input guardrails check each request, runtime guardrails sit between the agents and the gateways, and output guardrails check each reply. Agents and workflows reach everything through a security and governance layer with two paths. Model calls go through an LLM gateway to the model set: Claude, GPT, Gemini, Llama or Mistral. Tool calls go through a tool gateway: verified identity, authorization, human approval for sensitive calls, and limits and timeouts. Composio then runs them against the HR system, IT service desk, access management and data sources. Identity and approvals never pass through the agent. An end-to-end audit trail outside the application records every step and feeds a SIEM.](docs/security-architecture.svg)

- **Verified people, routing in code (1–3).** Employees sign in with SSO. Code sends each request to an agent or a
  fixed workflow.
- **Two governed paths (4–8).** Models sit behind one gateway and can be swapped. Tool calls are authorized
  independently of the model, sensitive ones need a person's approval, and Composio runs them as the user.
- **Guardrails for every agent (9).** Shared checks on input, actions and replies, stricter for agents that could do
  more harm. If a check fails, the request goes to a person.
- **Independent audit trail (10).** Every agent action is recorded where the application can't change it, and feeds
  the SIEM.
- **Platform services (11).** Backups, a secrets manager, monitoring, and an evaluation each model must pass.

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
