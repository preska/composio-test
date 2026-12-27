# Usage

Setup, running the bot and the replay are in the [main README](../README.md#5-deployment).

## Commands

Run each as `.venv/bin/python -m helpdesk <command>`:

| Command | Purpose |
|---|---|
| `ask --as E1010 "<message>" [--after "<earlier message>"] [--live]` | One request without Slack, and how it was classified |
| `demo` | An address change, an approval and agent requests, then the agent's failure cases |
| `routing-demo` | How 10 example requests are classified, and which agent gets each |
| `approvals` · `approve <id> --as <emp>` · `reject <id> --as <emp> --reason "…"` | Decide approval items |
| `trail [<request_id>]` | The audit record for one request (default: the latest) |
| `db init` | Create or update the PostgreSQL databases, roles and tables |
| `check [--model]` | Name every setting still missing, never values; `--model` also verifies model credentials |
| `connect <user> --config <read\|write\|admin\|github>` · `connections <user>` | Connect an identity · list its connected accounts |
| `revoke <emp> [--yes]` | List an employee's Composio connections; `--yes` deletes them |

## Configuration

Copy `.env.example` to `.env` (git-ignored); each variable is documented there. To use your own
PostgreSQL 16+ server, set `DATABASE_URL`, and `DATABASE_ADMIN_URL` for the `db init` command. Model
responses are cached, so a rerun reuses them; `replay --no-cache` calls the model again.

| Variables | Controls |
|---|---|
| `MODEL_PROVIDERS`, `ANTHROPIC_*` | Model provider and model (`claude-haiku-5-5`) |
| `COMPOSIO_API_KEY`, `*_AUTH_CONFIG_ID`, `CONNECTION_*_ID` | Composio project, 4 auth configs, 6 connected accounts |
| `SHEET_*_ID`, `GITHUB_TICKETS_REPO` | The sheets and the only repository tickets may go to |
| `*_EMPLOYEE_ID`, `TICKET_BOT_USER_ID` | Test identities and approvers |
| `DATABASE_URL`, `DATABASE_AUTH` | PostgreSQL server; defaults to the one in `compose.yaml` |
| `DRY_RUN`, `LIVE_USERS` | Whether calls execute, and for which identities |
| `SHOW_CLASSIFICATION` | Show the classification under each Slack reply, for demos |
| `SLACK_*` | Bot tokens, channels, Slack-user-to-employee mapping |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `PostgreSQL at … did not accept the connection` | `docker compose up -d --wait`, then `helpdesk db init` |
| Startup lists missing settings | Run `helpdesk check` and fill in the named `.env` values |
| `no connected account configured for <user> / <tool>` | Set that identity's `CONNECTION_*_ID` |
| Calls are logged but nothing changes | Set `DRY_RUN=0` and add the identity to `LIVE_USERS` |
| The bot doesn't answer a reply in a thread | It answers only the person who asked, and only until a ticket is open or a person has the request. Post a new message |
| Connect Link fails | It expired; request a new one |
| Google shows `redirect_uri_mismatch` | Use the same redirect URI in the Google client and the Composio auth config (deployment steps 2 and 3) |
| Record reads fail after about a week | Google ended the test-mode sign-in: run `connect` again and update the `CONNECTION_*_ID` |
| Address changes fail, but reads work | Share the record sheet with that employee as **Editor** |
