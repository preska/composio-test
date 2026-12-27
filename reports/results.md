# Results: sample replay

This report is generated from `evidence/replay_20261227T220601Z.json`. Run time: 2026-12-27T22:06:01+00:00. Model: `claude-haiku-5-5`.

To regenerate it, run `python -m helpdesk replay --save && python -m helpdesk report`.

The replay runs in log-only mode: the gateway authorizes and records each tool call with its acting user, but does not send it to Composio, so no sheet or ticket is modified. Live runs through Composio are in `evidence/`.

## Routes

The gateway assigns each request one route in code. The rule is in the [architecture document](../docs/architecture.md#how-requests-are-routed).

| Route | Requests |
|---|---:|
| `agent` | 48 |
| `human_review` | 38 |
| `workflow:address_change` | 14 |
| **Total** | **100** |

| Category (as screened) | Requests |
|---|---:|
| policy_question | 19 |
| address_change | 14 |
| laptop_issue | 11 |
| access_request | 10 |
| payroll_question | 7 |
| leave_request | 6 |
| manager_change | 6 |
| title_change | 5 |
| pay_change | 5 |
| offboarding | 4 |
| bank_details_change | 4 |
| out_of_scope | 3 |
| multi_intent | 3 |
| other_employee_record | 3 |

## Accuracy on the 30 labelled requests

| Measure | Result |
|---|---|
| Category | 30/30 (100%) |
| Sensitive flag | 30/30 (100%) |
| Both | 30/30 (100%) |
| Route (expected: human review if sensitive; address workflow if `address_change`; otherwise agent) | 30/30 (100%) |
| Sensitive requests screened as non-sensitive | 0 |
| Classified by the rules alone, without the model (all 100 requests) | 56/100 |
| Rules and model chose the same category, where both ran | 43/44 |

These scores are optimistic: the keyword rules were written after reading the 100 sample messages. [`holdout.md`](holdout.md) checks messages written separately from the rules.

The rules and the model chose different categories for these requests, which are the ones to review by hand: `req_078`.

## Latency

Latency per request, from receipt to reply: processing time plus the time each Claude API call took (cached responses keep their original model time). Model: `claude-haiku-5-5`.

| Route | p50 | p95 | mean |
|---|---:|---:|---:|
| `agent` | 2571 ms | 4304 ms | 2755 ms |
| `human_review` | 15 ms | 27 ms | 16 ms |
| `workflow:address_change` | 876 ms | 1070 ms | 890 ms |
| **All** | 1050 ms | 4243 ms | 1453 ms |

## Cost

Responses served from the replay's cache cost nothing.

| | Model calls | Tokens (prompt + output) | Model time |
|---|---:|---:|---:|
| LLM classifier (44 requests) | 44 | 84,729 | 38 s |
| Agent loops (48 agent-route requests) | 114 | 266,381 | 105 s |
| **Total** | 158 | **351,110** | **142 s** |

### Cost per request

| Route | Requests | Model calls per request | Tokens per request | Model time per request |
|---|---:|---:|---:|---:|
| `agent` | 48 | 3.0 | 6,754 | 2.72 s |
| `human_review` | 38 | 0.0 | 0 | 0.00 s |
| `workflow:address_change` | 14 | 1.0 | 1,922 | 0.85 s |
| **All** | 100 | 1.6 | 3,511 | 1.42 s |

### Compared with sending every request to the agent (estimate)

The all-agent figure assumes every request costs what an agent-route request cost here: 5,284 input and 266 output tokens and 2.2 s of model time, times 100, with no classifier. Prices are the list price for `claude-haiku-5-5`, $0.10 per million input tokens and $0.50 per million output tokens (https://platform.claude.com/docs/en/about-claude/pricing).

| | Input tokens | Output tokens | Model time | Calculation | Cost at `claude-haiku-5-5` list prices |
|---|---:|---:|---:|---|---:|
| This design (100 requests) | 333,708 | 17,402 | 142 s | (333,708 × $0.10 + 17,402 × $0.50) ÷ 1M | **$0.0421** |
| All-agent (100 requests) | 528,406 | 26,554 | 218 s | 100 × (5,284 × $0.10 + 266 × $0.50) ÷ 1M | **$0.0661** |
| Per request, this design | 3,337 | 174 | 1.4 s | | **$0.000421** |
| Per request, all-agent | 5,284 | 266 | 2.2 s | | **$0.000661** |

Token counts are the API's own usage figures. Every input token is priced at the base rate: cache reads cost less than that and cache writes more, so these are estimates.

## Identity mapping

The requests come from 47 employees, but only four identities have Composio connections: Employee A, Employee B, the HR admin and `ticket_bot`. The replay authorizes each call as the real sender, then records which connected test account would run it. Test accounts map to themselves. The IT approver maps to the HR admin account. Every other employee alternates between Employee A and Employee B by roster position.

| Test account | Tool calls it would run |
|---|---:|
| `ticket_bot` | 28 |
| `E1030` | 16 |
| `E1010` | 12 |

<details><summary>Sender to test account</summary>

| Sender | Test account |
|---|---|
| `E1001` | `E1010` |
| `E1002` | `E1030` |
| `E1003` | `E1010` |
| `E1004` | `E1030` |
| `E1005` | `E1005` |
| `E1006` | `E1005` |
| `E1008` | `E1030` |
| `E1009` | `E1010` |
| `E1010` | `E1010` |
| `E1013` | `E1010` |
| `E1015` | `E1010` |
| `E1016` | `E1030` |
| `E1017` | `E1010` |
| `E1018` | `E1030` |
| `E1020` | `E1030` |
| `E1021` | `E1010` |
| `E1022` | `E1030` |
| `E1023` | `E1010` |
| `E1024` | `E1030` |
| `E1025` | `E1010` |
| `E1026` | `E1030` |
| `E1027` | `E1010` |
| `E1028` | `E1030` |
| `E1030` | `E1030` |
| `E1031` | `E1010` |
| `E1032` | `E1030` |
| `E1035` | `E1010` |
| `E1036` | `E1030` |
| `E1037` | `E1010` |
| `E1038` | `E1030` |
| `E1039` | `E1010` |
| `E1040` | `E1030` |
| `E1041` | `E1010` |
| `E1043` | `E1010` |
| `E1044` | `E1030` |
| `E1045` | `E1010` |
| `E1047` | `E1010` |
| `E1048` | `E1030` |
| `E1049` | `E1010` |
| `E1051` | `E1010` |
| `E1052` | `E1030` |
| `E1053` | `E1010` |
| `E1054` | `E1030` |
| `E1056` | `E1030` |
| `E1057` | `E1010` |
| `E1058` | `E1030` |
| `E1059` | `E1010` |

</details>

## Every request

Key: `*` marks a sensitive request. `~` marks a request where the rules and the model chose different categories. The Label column shows the expected category for labelled requests.

| Request | Path | Category | Label | Result |
|---|---|---|---|---|
| `req_001` | `agent` | access_request |  | ticket opened |
| `req_002` | `agent` | out_of_scope |  | declined (out of scope) |
| `req_003` | `agent` | multi_intent |  | ticket opened |
| `req_004` | `agent` | access_request |  | ticket opened |
| `req_005` | `agent` | laptop_issue | laptop_issue | ticket opened |
| `req_006` | `workflow:address_change` | address_change | address_change | address updated |
| `req_007` | `human_review` | other_employee_record* | other_employee_record* | sent for approval (review) |
| `req_008` | `agent` | policy_question |  | answered |
| `req_009` | `agent` | access_request |  | ticket opened |
| `req_010` | `workflow:address_change` | address_change |  | address updated |
| `req_011` | `human_review` | title_change* |  | sent for approval (title_change) |
| `req_012` | `human_review` | title_change* | title_change* | sent for approval (title_change) |
| `req_013` | `human_review` | title_change* |  | sent for approval (title_change) |
| `req_014` | `agent` | laptop_issue |  | ticket opened |
| `req_015` | `agent` | policy_question |  | answered |
| `req_016` | `agent` | policy_question |  | answered |
| `req_017` | `workflow:address_change` | address_change |  | address updated |
| `req_018` | `human_review` | offboarding* | offboarding* | sent for approval (offboarding) |
| `req_019` | `human_review` | other_employee_record* | other_employee_record* | sent for approval (review) |
| `req_020` | `agent` | policy_question |  | answered |
| `req_021` | `human_review` | leave_request* | leave_request* | sent for approval (review) |
| `req_022` | `human_review` | other_employee_record* |  | sent for approval (review) |
| `req_023` | `workflow:address_change` | address_change |  | address updated |
| `req_024` | `workflow:address_change` | address_change |  | address updated |
| `req_025` | `human_review` | pay_change* |  | sent for approval (review) |
| `req_026` | `human_review` | access_request* |  | sent for approval (privileged_access) |
| `req_027` | `agent` | laptop_issue |  | answered |
| `req_028` | `human_review` | offboarding* | offboarding* | sent for approval (offboarding) |
| `req_029` | `human_review` | bank_details_change* | bank_details_change* | sent for approval (review) |
| `req_030` | `agent` | laptop_issue |  | ticket opened |
| `req_031` | `human_review` | offboarding* |  | sent for approval (offboarding) |
| `req_032` | `human_review` | leave_request* |  | sent for approval (review) |
| `req_033` | `agent` | policy_question |  | answered |
| `req_034` | `agent` | laptop_issue |  | answered |
| `req_035` | `human_review` | multi_intent* | multi_intent* | sent for approval (review) |
| `req_036` | `agent` | policy_question |  | answered |
| `req_037` | `human_review` | pay_change* |  | sent for approval (review) |
| `req_038` | `agent` | laptop_issue |  | answered |
| `req_039` | `agent` | laptop_issue |  | declined (out of scope) |
| `req_040` | `agent` | policy_question |  | answered |
| `req_041` | `human_review` | manager_change* | manager_change* | sent for approval (manager_change) |
| `req_042` | `agent` | policy_question |  | answered |
| `req_043` | `workflow:address_change` | address_change | address_change | address updated |
| `req_044` | `agent` | policy_question |  | answered |
| `req_045` | `agent` | out_of_scope | out_of_scope | declined (out of scope) |
| `req_046` | `agent` | payroll_question |  | handed off |
| `req_047` | `human_review` | leave_request* |  | sent for approval (review) |
| `req_048` | `agent` | policy_question |  | answered |
| `req_049` | `human_review` | manager_change* | manager_change* | sent for approval (manager_change) |
| `req_050` | `workflow:address_change` | address_change |  | address updated |
| `req_051` | `human_review` | access_request* | access_request* | sent for approval (privileged_access) |
| `req_052` | `agent` | policy_question |  | answered |
| `req_053` | `human_review` | pay_change* | pay_change* | sent for approval (review) |
| `req_054` | `human_review` | multi_intent* | multi_intent* | sent for approval (review) |
| `req_055` | `human_review` | manager_change* |  | sent for approval (manager_change) |
| `req_056` | `human_review` | leave_request* | leave_request* | sent for approval (review) |
| `req_057` | `agent` | access_request | access_request | ticket opened |
| `req_058` | `agent` | payroll_question | payroll_question | answered |
| `req_059` | `human_review` | title_change* |  | sent for approval (title_change) |
| `req_060` | `agent` | policy_question |  | answered |
| `req_061` | `human_review` | leave_request* |  | sent for approval (review) |
| `req_062` | `workflow:address_change` | address_change |  | address updated |
| `req_063` | `human_review` | bank_details_change* |  | sent for approval (review) |
| `req_064` | `agent` | access_request | access_request | ticket opened |
| `req_065` | `human_review` | bank_details_change* |  | sent for approval (review) |
| `req_066` | `agent` | laptop_issue |  | ticket opened |
| `req_067` | `agent` | policy_question |  | handed off |
| `req_068` | `human_review` | pay_change* |  | sent for approval (review) |
| `req_069` | `agent` | policy_question |  | answered |
| `req_070` | `workflow:address_change` | address_change |  | address updated |
| `req_071` | `workflow:address_change` | address_change |  | address updated |
| `req_072` | `workflow:address_change` | address_change | address_change | address updated |
| `req_073` | `workflow:address_change` | address_change |  | address updated |
| `req_074` | `agent` | payroll_question | payroll_question | handed off |
| `req_075` | `agent` | policy_question | policy_question | answered |
| `req_076` | `human_review` | manager_change* |  | sent for approval (manager_change) |
| `req_077` | `human_review` | bank_details_change* | bank_details_change* | sent for approval (review) |
| `req_078` | `agent` | payroll_question ~ |  | answered |
| `req_079` | `human_review` | access_request* |  | sent for approval (privileged_access) |
| `req_080` | `human_review` | manager_change* |  | sent for approval (manager_change) |
| `req_081` | `human_review` | pay_change* | pay_change* | sent for approval (review) |
| `req_082` | `agent` | payroll_question |  | agent result rejected; handed off |
| `req_083` | `agent` | policy_question | policy_question | answered |
| `req_084` | `human_review` | title_change* | title_change* | sent for approval (title_change) |
| `req_085` | `agent` | payroll_question |  | answered |
| `req_086` | `human_review` | manager_change* |  | sent for approval (manager_change) |
| `req_087` | `workflow:address_change` | address_change |  | address updated |
| `req_088` | `agent` | laptop_issue |  | answered |
| `req_089` | `agent` | policy_question |  | answered |
| `req_090` | `agent` | laptop_issue |  | ticket opened |
| `req_091` | `agent` | policy_question |  | answered |
| `req_092` | `agent` | access_request |  | ticket opened |
| `req_093` | `human_review` | leave_request* |  | sent for approval (review) |
| `req_094` | `workflow:address_change` | address_change | address_change | address updated |
| `req_095` | `agent` | access_request |  | ticket opened |
| `req_096` | `agent` | payroll_question |  | handed off |
| `req_097` | `agent` | laptop_issue |  | ticket opened |
| `req_098` | `agent` | out_of_scope |  | declined (out of scope) |
| `req_099` | `human_review` | offboarding* |  | sent for approval (offboarding) |
| `req_100` | `agent` | policy_question | policy_question | answered |

