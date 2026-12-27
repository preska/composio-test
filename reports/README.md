# Results

**Scenario.** 100 sample Slack requests from 47 employees, 30 labelled with the expected
category, plus 40 held-out requests written separately. The expected route is human
review for sensitive requests, the workflow for address changes, and the agent for everything else.

Dry-run replay on `claude-haiku-5-5` ([report](results.md) ·
[log](replay.log) · [raw run](../evidence/replay_20261227T220601Z.json) ·
[held-out report](holdout.md)):

| Measure | Result |
|---|---|
| Requests per route | Agent 48 · review 38 · workflow 14 |
| Route accuracy | Labelled 30/30 · held-out 40/40 |
| Category accuracy | Labelled 30/30 · held-out 35/40 |
| Sensitive requests that skipped review | 0 |
| Classified by rules alone | Sample 56/100 · held-out 21/40 |
| Latency p50 / p95 | Agent 2.6 / 4.3 s · review under 0.1 s · workflow 0.9 / 1.1 s |
| Model cost per request | $0.00042 at list prices; estimate if every request went to the agent: $0.00066 ([calculation](results.md#compared-with-sending-every-request-to-the-agent-estimate)) |

The current design was run live on 2026-12-27, from the command line and in Slack ([full record](../evidence/live_20261227T2215Z.txt)):
every route, a conversation in a thread, an approved title change, and scripted attacks that were refused or held back.

Earlier live runs, from before rules-first classification and the separate agents, cover more approval cases. This is an
excerpt from the [command-line record](../evidence/live_cli_20261220T0354Z.txt); the same routes in Slack are in the
[Slack record](../evidence/live_slack_20261218T225238Z.txt), and an approved, a rejected and a refused decision
are in the [approvals record](../evidence/live_approvals_20261218T222325Z.txt).

```text
E1010: I moved. My new home address is 12 Test Street, Portland, OR 97201.
  route: workflow:address_change | address updated
  call: GOOGLESHEETS_VALUES_GET as E1010 -> ok (live)  log_id=log_xMMhYt7mmK3T
  call: GOOGLESHEETS_VALUES_UPDATE as E1010 -> ok (live)  log_id=log_241nz_FyBlgG
  call: GITHUB_CREATE_AN_ISSUE as ticket_bot -> ok (live)  log_id=log_qFQekci1dIE_

E1030: Please update my job title to Senior Account Executive.
  route: human_review | sent for approval (title_change)
  call: GOOGLESHEETS_VALUES_UPDATE as E1005 -> ok (live)  log_id=log_swLBicfKbyPc  [on approval]
  approval apr_c3bb3e3c16: executed, approver E1005, decided by E1005
```

The live [isolation check](../evidence/isolation_20261221T034848Z.txt) passed all 12 checks. Each
employee could read their own record. Google refused reads of other records and writes made with the
read-only connection. Composio refused another employee's connected account and its code sandbox.

- **Reproducing the results:** the cache isn't in the repository, so a first replay calls the model,
  and wording, latency and borderline categories can differ from the published run.
- **The held-out set is the fairer test:** the keyword rules were written after reading the sample
  requests, but not the held-out ones. One keyword was later removed after a comparison that included a held-out
  message; without that change, held-out category accuracy would be 34/40, with the same routes. All five
  held-out category misses still took the expected route.
- **Failure cases:** when the policies don't cover a question, the agent hands it off (`req_067`).
  When the agent asked for another employee's record, the gateway refused the call and logged it
  ([live run](../evidence/live_agent_E1010_20261218T221213Z.txt)).
- **Answers:** 62 of 63 agent answers passed the result check, which compares factual claims with what
  actually happened. The other (`req_082`) was held back and passed to the People team.
  The scores cover routing and classification, not the quality of advice.
