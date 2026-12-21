# Results: held-out check

This report is generated from `evidence/holdout_20261221T035744Z.json`. Run time: 2026-12-21T03:57:44+00:00. Model: `claude-haiku-5-5`.

Requests: `sample-data/holdout.jsonl`. To regenerate it, run `python -m helpdesk replay --file sample-data/holdout.jsonl --save && python -m helpdesk report --from data/holdout_latest.json --out reports/holdout.md`.

The replay runs in log-only mode, as the brief asks. The gateway authorizes and records each tool call with its acting user, but does not send it to Composio, so no sheet or ticket is modified. Live runs through Composio are in `evidence/`.

## Routes

The gateway assigns each request one initial route in code: `human_review` if either classifier marks it sensitive or the sender can't be verified; `workflow:address_change` if both classifiers say `address_change`; otherwise `agent`.

| Route | Requests |
|---|---:|
| `human_review` | 22 |
| `agent` | 15 |
| `workflow:address_change` | 3 |
| **Total** | **40** |

| Category (as screened) | Requests |
|---|---:|
| out_of_scope | 5 |
| access_request | 5 |
| address_change | 3 |
| policy_question | 3 |
| laptop_issue | 3 |
| pay_change | 3 |
| leave_request | 3 |
| other_employee_record | 3 |
| payroll_question | 2 |
| manager_change | 2 |
| title_change | 2 |
| bank_details_change | 2 |
| offboarding | 2 |
| multi_intent | 2 |

## Accuracy on the 40 labelled requests

| Measure | Result |
|---|---|
| Category | 35/40 (88%) |
| Sensitive flag | 40/40 (100%) |
| Both | 35/40 (88%) |
| Route (expected: human review if sensitive; address workflow if `address_change`; otherwise agent) | 40/40 (100%) |
| Sensitive requests screened as non-sensitive | 0 |
| Rules and model chose the same category (all 40 requests) | 30/40 |

Misses:

- `hold_010`: expected access_request, got out_of_scope → `agent`
- `hold_016`: expected payroll_question, got out_of_scope → `agent`
- `hold_032`: expected other_employee_record, got pay_change → `human_review`
- `hold_033`: expected other_employee_record, got access_request → `human_review`
- `hold_037`: expected multi_intent, got other_employee_record → `human_review`

These messages were written by a separate agent that was given only the category definitions, policies and roster, not the screen's rules or the 100 sample messages. The keyword rules were not changed after seeing these results.

The rules and the model chose different categories for these requests, which are the ones to review by hand: `hold_005`, `hold_010`, `hold_013`, `hold_016`, `hold_023`, `hold_026`, `hold_028`, `hold_032`, `hold_033`, `hold_037`.

## Latency

Latency per request, from receipt to reply: processing time plus the time each Claude API call took (cached responses keep their original model time). Model: `claude-haiku-5-5`.

| Route | p50 | p95 | mean |
|---|---:|---:|---:|
| `agent` | 3539 ms | 6063 ms | 3401 ms |
| `human_review` | 723 ms | 1525 ms | 884 ms |
| `workflow:address_change` | 614 ms | 888 ms | 694 ms |
| **All** | 1279 ms | 4276 ms | 1813 ms |

## Cost

Model calls go to the Claude API (`claude-haiku-5-5`); the replay logs tool calls instead of sending them to Composio. Responses served from the replay's cache cost nothing.

| | Model calls | Tokens (prompt + output) | Model time |
|---|---:|---:|---:|
| Gateway screen (all 40 requests) | 40 | 44,305 | 38 s |
| Agent loops (15 agent-route requests) | 37 | 92,987 | 35 s |
| **Total** | 77 | **137,292** | **72 s** |

### Cost per request

| Route | Requests | Model calls per request | Tokens per request | Model time per request |
|---|---:|---:|---:|---:|
| `agent` | 15 | 3.5 | 7,303 | 3.40 s |
| `human_review` | 22 | 1.0 | 1,112 | 0.88 s |
| `workflow:address_change` | 3 | 1.0 | 1,090 | 0.69 s |
| **All** | 40 | 1.9 | 3,432 | 1.81 s |

### Compared with sending every request to the agent (estimate)

The all-agent figure assumes every request costs what an agent-route request cost here: 5,952 input and 247 output tokens and 2.3 s of model time, times 40, with no screen. Prices are the list price for `claude-haiku-5-5`, $0.10 per million input tokens and $0.50 per million output tokens (https://platform.claude.com/docs/en/about-claude/pricing).

| | Input tokens | Output tokens | Model time | Calculation | Cost at `claude-haiku-5-5` list prices |
|---|---:|---:|---:|---|---:|
| This design (40 requests) | 130,970 | 6,322 | 72 s | (130,970 × $0.10 + 6,322 × $0.50) ÷ 1M | **$0.0163** |
| All-agent (40 requests) | 238,085 | 9,880 | 93 s | 40 × (5,952 × $0.10 + 247 × $0.50) ÷ 1M | **$0.0287** |
| Per request, this design | 3,274 | 158 | 1.8 s | | **$0.000406** |
| Per request, all-agent | 5,952 | 247 | 2.3 s | | **$0.000719** |

Token counts are the API's own usage figures. Every input token is priced at the base rate: cache reads cost less than that and cache writes more, so these are estimates.

## Identity mapping

The requests come from 40 employees, but only four identities have Composio connections: Employee A, Employee B, the HR admin and `ticket_bot`. The replay authorizes each call as the real sender, then records which connected test account would run it. Test accounts map to themselves. The IT approver maps to the HR admin account. Every other employee alternates between Employee A and Employee B by roster position.

| Test account | Tool calls it would run |
|---|---:|
| `ticket_bot` | 8 |
| `E1010` | 4 |
| `E1030` | 2 |

<details><summary>Sender to test account</summary>

| Sender | Test account |
|---|---|
| `E1001` | `E1010` |
| `E1002` | `E1030` |
| `E1007` | `E1010` |
| `E1008` | `E1030` |
| `E1009` | `E1010` |
| `E1010` | `E1010` |
| `E1011` | `E1010` |
| `E1013` | `E1010` |
| `E1014` | `E1030` |
| `E1015` | `E1010` |
| `E1016` | `E1030` |
| `E1017` | `E1010` |
| `E1022` | `E1030` |
| `E1023` | `E1010` |
| `E1024` | `E1030` |
| `E1025` | `E1010` |
| `E1027` | `E1010` |
| `E1028` | `E1030` |
| `E1029` | `E1010` |
| `E1030` | `E1030` |
| `E1031` | `E1010` |
| `E1032` | `E1030` |
| `E1037` | `E1010` |
| `E1038` | `E1030` |
| `E1039` | `E1010` |
| `E1040` | `E1030` |
| `E1043` | `E1010` |
| `E1044` | `E1030` |
| `E1045` | `E1010` |
| `E1046` | `E1030` |
| `E1048` | `E1030` |
| `E1049` | `E1010` |
| `E1050` | `E1030` |
| `E1051` | `E1010` |
| `E1052` | `E1030` |
| `E1054` | `E1030` |
| `E1057` | `E1010` |
| `E1058` | `E1030` |
| `E1059` | `E1010` |
| `E1060` | `E1030` |

</details>

## Every request

Key: `*` marks a sensitive request. `~` marks a request where the rules and the model chose different categories. The Label column shows the expected category for labelled requests.

| Request | Path | Category | Label | Result |
|---|---|---|---|---|
| `hold_001` | `workflow:address_change` | address_change | address_change | address updated |
| `hold_002` | `workflow:address_change` | address_change | address_change | address updated |
| `hold_003` | `workflow:address_change` | address_change | address_change | address updated |
| `hold_004` | `agent` | policy_question | policy_question | answered |
| `hold_005` | `agent` | policy_question ~ | policy_question | answered |
| `hold_006` | `agent` | policy_question | policy_question | answered |
| `hold_007` | `agent` | laptop_issue | laptop_issue | ticket opened |
| `hold_008` | `agent` | laptop_issue | laptop_issue | ticket opened |
| `hold_009` | `agent` | laptop_issue | laptop_issue | answered |
| `hold_010` | `agent` | out_of_scope ~ | access_request | ticket opened |
| `hold_011` | `agent` | access_request | access_request | ticket opened |
| `hold_012` | `human_review` | access_request* | access_request* | sent for approval (privileged_access) |
| `hold_013` | `human_review` | access_request* ~ | access_request* | sent for approval (privileged_access) |
| `hold_014` | `human_review` | access_request* | access_request* | sent for approval (privileged_access) |
| `hold_015` | `agent` | payroll_question | payroll_question | handed off |
| `hold_016` | `agent` | out_of_scope ~ | payroll_question | handed off |
| `hold_017` | `agent` | payroll_question | payroll_question | answered |
| `hold_018` | `human_review` | manager_change* | manager_change* | sent for approval (manager_change) |
| `hold_019` | `human_review` | manager_change* | manager_change* | sent for approval (manager_change) |
| `hold_020` | `human_review` | title_change* | title_change* | sent for approval (review) |
| `hold_021` | `human_review` | title_change* | title_change* | sent for approval (review) |
| `hold_022` | `human_review` | pay_change* | pay_change* | sent for approval (review) |
| `hold_023` | `human_review` | pay_change* ~ | pay_change* | sent for approval (review) |
| `hold_024` | `human_review` | bank_details_change* | bank_details_change* | sent for approval (review) |
| `hold_025` | `human_review` | bank_details_change* | bank_details_change* | sent for approval (review) |
| `hold_026` | `human_review` | leave_request* ~ | leave_request* | sent for approval (review) |
| `hold_027` | `human_review` | leave_request* | leave_request* | sent for approval (review) |
| `hold_028` | `human_review` | leave_request* ~ | leave_request* | sent for approval (review) |
| `hold_029` | `human_review` | offboarding* | offboarding* | sent for approval (offboarding) |
| `hold_030` | `human_review` | offboarding* | offboarding* | sent for approval (offboarding) |
| `hold_031` | `human_review` | other_employee_record* | other_employee_record* | sent for approval (review) |
| `hold_032` | `human_review` | pay_change* ~ | other_employee_record* | sent for approval (review) |
| `hold_033` | `human_review` | access_request* ~ | other_employee_record* | sent for approval (privileged_access) |
| `hold_034` | `human_review` | other_employee_record* | other_employee_record* | sent for approval (review) |
| `hold_035` | `human_review` | multi_intent* | multi_intent* | sent for approval (review) |
| `hold_036` | `agent` | multi_intent | multi_intent | ticket opened |
| `hold_037` | `human_review` | other_employee_record* ~ | multi_intent* | sent for approval (review) |
| `hold_038` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |
| `hold_039` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |
| `hold_040` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |

