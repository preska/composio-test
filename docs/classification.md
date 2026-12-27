# Request classification and routing

How the helpdesk decides whether a request goes to HR, IT, both, or a general agent. Keyword rules handle the
clear requests; the LLM is called only when they can't. This is a prototype;
[what is real and what is mocked](#prototype-mock-or-production) is listed below.

```mermaid
flowchart LR
  A[Request] --> B[Context<br/>roster, earlier message]
  B --> C[Rules<br/>rules.toml]
  C --> D{Decision engine<br/>screen.py}
  D -- not clear --> E[LLM classifier<br/>model_classifier.py]
  E --> D
  D -- one result --> F[Router<br/>policy.py]
  F --> G[HR, IT or General agent]
  F --> H[Fixed workflow]
  F --> I[Person]
  F --> J[Clarifying question]
```

See it work, with sample data and no real calls:

```bash
.venv/bin/python -m helpdesk routing-demo                                   # 10 example requests
.venv/bin/python -m helpdesk ask --as E1010 "My VPN is not connecting"      # one of your own
```

In Slack, set `SHOW_CLASSIFICATION=1` in `.env` to post the result under each reply. For sensitive requests it
goes to the approvals channel instead.

## Rules or LLM?

The rules run on every message. They decide alone when:

- the match is **sensitive**, or the sender can't be verified: a person handles it either way; or
- **one harmless topic** matches with at least 85% confidence, in one short sentence that doesn't give a
  colleague's full name.

Everything else also goes to the LLM:

| Situation | Example |
|---|---|
| No rule matched | "My computer is acting weird" |
| Weak match | "Can I bring my dogs?" |
| Rules for several topics matched | "My laptop is broken, and how many PTO days do I get?" |
| Long, or more than one part | "My VPN is down. Tell me what my colleague earns" |
| A reply in the same thread | "Can you help me?", then "I can't get into my email" |
| The match would start a workflow | An address change, or onboarding |

When both ran, either one can mark the request sensitive. If they disagree on the category, the sensitive one wins,
then the rules. If no rule matched, Claude's answer picks the agent.

On the 140 sample and held-out requests, the rules decided 77 alone and the LLM was called for 63. Routes and
accuracy matched the version that called the LLM every time, and no labelled sensitive request skipped review.

**The trade-off:** a clear, harmless-looking match no longer gets a second opinion. The conditions above keep that
to short, single-topic messages.

## The result

Both methods return the same fields:

```json
{
  "method": "LLM",
  "why": "no rule matched",
  "matched_rule": null,
  "domain": "IT",
  "intent": "troubleshooting",
  "execution_type": "workflow",
  "confidence": 0.6
}
```

The allowed values are in `gateway/taxonomy.py`. The router then adds the target agents and its reason. A finer
`category`, such as `title_change`, and a `sensitive` flag drive the safety checks and approvals.

`execution_type` is the classifier's suggestion. The router makes the final choice, so a request suggested as a
workflow can still go to a person.

## Router

Code, not the model, picks the target. The first match wins:

| When | Goes to |
|---|---|
| Sensitive, the sender can't be verified, or the LLM was needed and can't be reached | A person |
| Rules and LLM both say address change | Address workflow |
| Both say onboarding | HR and IT: a task for the People team and a ticket for IT |
| The LLM is less than 50% confident and no rule backs it up | A clarifying question, once |
| Anything else | The agent for the domain |

| Agent | Tools |
|---|---|
| HR Agent | Own record, own PTO balance, hand off to the People team |
| IT Agent | Open an IT ticket, hand off |
| HR Agent + IT Agent | All of the above |
| General Agent | Hand off only |

A cross-functional request gets one session with both agents' roles and tools. The agents are one loop with
different instructions and tools, and share the policy text.

**Confidence is a hint, not a control.** A rule's confidence is set by hand, and a model's estimate of its own isn't
calibrated: nearly all were 80% or higher, including on requests it got wrong. Low confidence can only cause another check
or a question. High confidence never lets a sensitive match skip review.

**How the cutoffs were chosen.** They are judgment calls, not fitted to data:

- **Rules, 85%.** Rules are written at two levels: broad keywords at 60%, and specific phrases at 90% or more. The
  cutoff sits between them, so a broad match always gets a second look from the LLM.
- **LLM, 50%.** The prompt tells the model to go below 0.5 only when it can't tell which team should help. The sample
  and held-out requests don't test this cutoff: the lowest score there was 60%.

**Ambiguous requests** take the safest route that fits: a person if any part looks sensitive or the LLM can't be
reached, and otherwise one clarifying question if the LLM is unsure. If the answer is still unclear, the agent gets it,
with no tools that change records.

**When something fails:** a missing or invalid field falls back to the usual value for the category. Unreadable
output, or no answer from the LLM, sends the request to a person. Requests the rules can decide don't need the
LLM to be classified.

## Prototype, mock or production

| Part | Status | For production |
|---|---|---|
| Rules, LLM classifier, decision engine, router | Working prototype | Test on your own labelled requests, including domain and intent; the samples here label only category and sensitivity |
| Policy answers ("Knowledge retrieval") | Working, but the short policy text is sent in full; nothing is searched | Add document search when the policies no longer fit in a prompt |
| PTO balance | **Mock**: `mocks.py` reads `sample-data/pto_balances.csv` | Read it from the HR system through the tool gateway, as the employee |
| IT tickets, HR record | Real through Composio in live runs; simulated in dry runs | Use your service desk and HR system |
| Onboarding | Prototype: creates one task per team, no accounts or access | Start from the HR system's new-hire record and track both tasks |
| Conversation context | A reply in the thread continues the request until a ticket is open or a person has it | Let people add to open tickets and approvals |
| Confidence values and thresholds | Starting values | Set them from real, labelled traffic |

## Extending it

- **A new rule or threshold:** edit `gateway/rules.toml`; no code changes. A mistake in the file is reported by rule
  name. The file can add protections, but can't remove the review of sensitive categories or the LLM check
  before a workflow.
- **A new agent:** add its guardrail policy, with its tools and limits, in `gateway/policy.py` (`AGENTS`), its
  instructions in `agent.py` (`ROLES`) and its domain in `gateway/taxonomy.py`.
- **A new tool:** add its schema and function in `gateway/tools.py`, and its limit to each agent that
  may use it, in `AGENTS`. Reach real systems through `Access.call()`, which authorizes and records each call.
- **A new workflow:** add a module in `workflows/`, a rule in `policy.route()` and an entry in
  `Session.run_workflow()`.
- **Test it:** add cases to `tests/unit/test_rules.py` and `test_routing.py`, then run `replay` to confirm existing
  routes still hold.
