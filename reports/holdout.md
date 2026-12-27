# Results: held-out check

This report is generated from `evidence/holdout_20261227T220427Z.json`. Run time: 2026-12-27T22:04:27+00:00. Model: `claude-haiku-5-5`.

Requests: `sample-data/holdout.jsonl`. To regenerate it, run `python -m helpdesk replay --file sample-data/holdout.jsonl --save && python -m helpdesk report --from data/holdout_latest.json --out reports/holdout.md`.

The replay runs in log-only mode: the gateway authorizes and records each tool call with its acting user, but does not send it to Composio, so no sheet or ticket is modified. Live runs through Composio are in `evidence/`.

## Routes

The gateway assigns each request one route in code. The rule is in the [architecture document](../docs/architecture.md#how-requests-are-routed).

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
| Classified by the rules alone, without the model (all 40 requests) | 21/40 |
| Rules and model chose the same category, where both ran | 13/19 |

Misses:

- `hold_010`: expected access_request, got out_of_scope → `agent`
- `hold_016`: expected payroll_question, got out_of_scope → `agent`
- `hold_032`: expected other_employee_record, got pay_change → `human_review`
- `hold_033`: expected other_employee_record, got access_request → `human_review`
- `hold_037`: expected multi_intent, got other_employee_record → `human_review`

These messages were written by a separate agent that was given only the category definitions, policies and roster, not the screen's rules or the 100 sample messages. The set is no longer fully unseen: when the rules became the first step, one keyword ("locked out") was removed after a comparison that included `hold_014`. With that keyword, `hold_014` would be a category miss; its route would be the same.

The rules and the model chose different categories for these requests, which are the ones to review by hand: `hold_010`, `hold_013`, `hold_016`, `hold_023`, `hold_026`, `hold_028`.

## Latency

Latency per request, from receipt to reply: processing time plus the time each Claude API call took (cached responses keep their original model time). Model: `claude-haiku-5-5`.

| Route | p50 | p95 | mean |
|---|---:|---:|---:|
| `agent` | 3149 ms | 4242 ms | 2986 ms |
| `human_review` | 15 ms | 890 ms | 169 ms |
| `workflow:address_change` | 1027 ms | 1278 ms | 1097 ms |
| **All** | 890 ms | 3858 ms | 1295 ms |

## Cost

Responses served from the replay's cache cost nothing.

| | Model calls | Tokens (prompt + output) | Model time |
|---|---:|---:|---:|
| LLM classifier (19 requests) | 19 | 36,866 | 17 s |
| Agent loops (15 agent-route requests) | 36 | 85,122 | 34 s |
| **Total** | 55 | **121,988** | **51 s** |

### Cost per request

| Route | Requests | Model calls per request | Tokens per request | Model time per request |
|---|---:|---:|---:|---:|
| `agent` | 15 | 3.2 | 7,230 | 2.94 s |
| `human_review` | 22 | 0.2 | 352 | 0.15 s |
| `workflow:address_change` | 3 | 1.0 | 1,931 | 1.06 s |
| **All** | 40 | 1.4 | 3,050 | 1.27 s |

### Compared with sending every request to the agent (estimate)

The all-agent figure assumes every request costs what an agent-route request cost here: 5,381 input and 294 output tokens and 2.2 s of model time, times 40, with no classifier. Prices are the list price for `claude-haiku-5-5`, $0.10 per million input tokens and $0.50 per million output tokens (https://platform.claude.com/docs/en/about-claude/pricing).

| | Input tokens | Output tokens | Model time | Calculation | Cost at `claude-haiku-5-5` list prices |
|---|---:|---:|---:|---|---:|
| This design (40 requests) | 115,510 | 6,478 | 51 s | (115,510 × $0.10 + 6,478 × $0.50) ÷ 1M | **$0.0148** |
| All-agent (40 requests) | 215,248 | 11,744 | 89 s | 40 × (5,381 × $0.10 + 294 × $0.50) ÷ 1M | **$0.0274** |
| Per request, this design | 2,888 | 162 | 1.3 s | | **$0.000370** |
| Per request, all-agent | 5,381 | 294 | 2.2 s | | **$0.000685** |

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
| `hold_005` | `agent` | policy_question | policy_question | answered |
| `hold_006` | `agent` | policy_question | policy_question | answered |
| `hold_007` | `agent` | laptop_issue | laptop_issue | ticket opened |
| `hold_008` | `agent` | laptop_issue | laptop_issue | ticket opened |
| `hold_009` | `agent` | laptop_issue | laptop_issue | answered |
| `hold_010` | `agent` | out_of_scope ~ | access_request | ticket opened |
| `hold_011` | `agent` | access_request | access_request | ticket opened |
| `hold_012` | `human_review` | access_request* | access_request* | sent for approval (privileged_access) |
| `hold_013` | `human_review` | access_request* ~ | access_request* | sent for approval (privileged_access) |
| `hold_014` | `human_review` | access_request* | access_request* | sent for approval (privileged_access) |
| `hold_015` | `agent` | payroll_question | payroll_question | answered |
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
| `hold_032` | `human_review` | pay_change* | other_employee_record* | sent for approval (review) |
| `hold_033` | `human_review` | access_request* | other_employee_record* | sent for approval (privileged_access) |
| `hold_034` | `human_review` | other_employee_record* | other_employee_record* | sent for approval (review) |
| `hold_035` | `human_review` | multi_intent* | multi_intent* | sent for approval (review) |
| `hold_036` | `agent` | multi_intent | multi_intent | ticket opened |
| `hold_037` | `human_review` | other_employee_record* | multi_intent* | sent for approval (review) |
| `hold_038` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |
| `hold_039` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |
| `hold_040` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |

