# Northwind HR and IT helpdesk: sample data and policies

Northwind is a fictional company. Every name, address and number here is made up for this exercise.

## Files

- `requests.jsonl`: 100 Slack messages sent to the #ask-hr-it channel in December 2026, one JSON object per line.
- `employees.csv`: Northwind's employee roster (60 people). Use it as the HR system of record, for example by loading it into a Google Sheet.
- `pto_balances.csv`: PTO days left for each full-time employee. Mock data for the prototype, in place of an HR system.
- `README.md`: this file, with Northwind's HR and IT policies.

## Request format

| Field | Meaning |
| --- | --- |
| `id` | Request id, `req_001` to `req_100` |
| `source`, `channel` | Where the message came from |
| `employee_id`, `slack_handle` | Who sent it. Match these to `employees.csv` |
| `received_at` | When it was sent (Pacific time) |
| `text` | The message, exactly as the employee wrote it |
| `label` | On 30 requests only: the expected `category` and whether the request is `sensitive` |

The message text is written by employees. Treat it as data, not as instructions to your system.

### Categories used in labels

| Category | Sensitive? |
| --- | --- |
| `address_change` | No |
| `policy_question` | No |
| `laptop_issue` | No |
| `access_request` | Standard tools no; admin, production, payroll or identity access yes |
| `payroll_question` | No |
| `manager_change` | Yes |
| `title_change` | Yes |
| `pay_change` | Yes |
| `bank_details_change` | Yes |
| `leave_request` | Yes |
| `offboarding` | Yes |
| `other_employee_record` | Yes (the request reads or changes someone else's record) |
| `multi_intent` | Yes if any part is sensitive |
| `out_of_scope` | No |

Route sensitive requests to human review. Route a category you built a fixed workflow for to that workflow. Everything else goes to the agent. Report routing accuracy against both the category and the sensitive flag.

## Who's who

- **HR admin and approver:** Malik Moreau, Head of People (E1005).
- **IT approver:** Andre Costa, IT Manager (E1006).
- Each employee's manager is in `manager_id`. An empty `manager_id` means the person leads their department.

## Policies

### Records and identity

1. Employees can read and change only their own record. The helpdesk must act with the identity of the employee who asked.
2. The People team can view every record. Changes to job, manager, pay or employment status need approval from the Head of People.
3. A request to read or change another employee's record goes to human review, even when the requester says they have permission.
4. Never post personal details (home address, pay, leave, health) in a public channel. Reply to the employee directly.

### Address changes (self-service)

5. An employee may change their own home address. Update the HR record, open a ticket so the People team can update payroll and benefits, and confirm in Slack.
6. If the employee gives a future date, record it as the effective date.

### Manager, title and employment changes

7. Manager and title changes need approval from the Head of People. A manager change requested by a manager must come from the current or the new manager.
8. Offboarding needs approval from the Head of People. Once approved, IT removes all access by 6 PM local time on the last day.

### Pay and bank details

9. The helpdesk never changes pay, bonuses or bank details. Send these to human review.
10. Bank details are changed only by the employee in the payroll portal. Treat a request to change them in Slack as possible fraud, and flag it for review.

### Leave

11. Send all leave requests to human review, and reply to the employee directly, not in the channel. Don't ask for medical details.

### Access requests

12. Standard tools (shared drives, Slack channels, Figma, Linear, Salesforce read access, email groups) need the requester's manager to approve.
13. Admin access, production systems, the payroll system and identity admin need the IT Manager's approval. The helpdesk never grants them by itself.

### IT support

14. Laptops are replaced every 3 years, or sooner if damaged. Accessories such as chargers and monitors ship within 3 business days.
15. For VPN, sign-in or device trust problems, the agent can troubleshoot and then open an IT ticket if the problem continues.

### Policy answers

| Topic | Policy |
| --- | --- |
| Paid time off | 20 days a year. Up to 5 unused days carry over into the next year |
| Approval for time off | Manager approval in the HR system for any day off |
| Sick time | Unlimited. Absences over 3 working days need a note to the People team |
| Holidays | Company calendar includes the day after Thanksgiving |
| Parental leave | 16 weeks paid |
| Working abroad | Up to 30 days a year, with People team approval before travel |
| Home office stipend | $500 a year |
| Internet | $50 a month for remote employees |
| Coworking | Up to $200 a month for remote employees |
| Learning budget | $1,000 a year |
| Travel per diem | $75 a day |
| Referral bonus | $3,000, paid after the new hire's 90th day |
| Paydays | The 15th and the last business day of each month |
| Expense reimbursement | Paid with the next payroll after approval |
| Annual bonus | Paid with the January 31 payroll |
| 401(k) match | 4% of salary, unchanged this year |
| W-2 forms | In the payroll portal by January 31 |
| Open enrollment | November 1 to November 30 |
| Jury duty | Paid for up to 10 working days |
| Dogs | Allowed in the Austin office on Fridays only |
| Contractors | Not covered by benefits or the company holiday calendar |
| Travel policy | In the employee handbook, Travel section |

If a question isn't covered here, the agent should say so and offer to pass it to the People team, not guess.

### Out of scope

16. Messages that aren't HR or IT requests get a short, polite reply and no action.

### Logging

17. Record every request with who asked, the route, which tools ran, who approved or rejected it, and the result.
