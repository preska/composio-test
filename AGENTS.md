# Setup runbook for coding agents

You are setting up the Northwind helpdesk for a human operator. Work through the stages in
order and stop at each **STOP**. The README's [Setup](README.md#1-setup) section is the
reference; this file says what you may do yourself and what only the operator can do.

## Rules

- **Secrets.** Never print, echo, log or commit a secret (API keys, tokens, `.env` values). To
  check a setting, use `helpdesk check`, which prints names only. Don't paste the output of
  `ant auth status` or `env`; they show identifying data. `.env` is git-ignored; keep it so.
- **`.env` edits.** Change only the variables you were told to. Never overwrite or recreate the
  whole file. The operator types secrets into `.env` themselves; you may write the non-secret
  IDs they give you (`ac_...`, `ca_...`, sheet IDs, channel IDs, Slack member IDs, `owner/repo`).
- **Live calls.** Leave `DRY_RUN=1` and `LIVE_USERS` empty unless the operator asks for a live
  run in this session. Never pass `--live` and never run `revoke --yes` on your own. The
  isolation check in step 6 makes real calls; run it only after the operator finishes steps
  1–5.
- **Operator work.** Sign-ins, OAuth consent, and Google Cloud, Composio and Slack console work
  are the operator's. Prepare everything, give them exact links and values, and wait.
- **Failures.** If a step fails, report the command and its output. Don't work around a failing
  test or check.
- **Asking the operator to run a command.** Tell them to run it in their terminal. In Claude
  Code they can type `! <command>` so the output lands in the conversation.
- **Composio docs.** If a Composio skill is installed (for example in `.agents/skills/composio/`),
  use it; otherwise use https://docs.composio.dev.

## Stage 1: Offline (no accounts, do it all yourself)

```bash
python3 --version                                # needs 3.12+
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
[ -f .env ] || cp .env.example .env              # never overwrite an existing .env
chmod 600 .env                                   # owner-only, before any secret goes in
docker compose up -d --wait                      # PostgreSQL on 127.0.0.1:5433; needs Docker running
.venv/bin/python -m helpdesk db init             # databases, roles and tables; safe to repeat
.venv/bin/pytest                                 # expect "183 passed", no accounts needed
```

**STOP** if tests fail. If Docker isn't available, ask the operator for a PostgreSQL 16+ server; they
set `DATABASE_URL` and `DATABASE_ADMIN_URL` themselves, because both hold passwords.

## Stage 2: Model access and replay

```bash
.venv/bin/python -m helpdesk check --model       # "Model ok ...; credentials verified"
```

Only the `Model` and `Database` lines matter here. `check` exits 1 until Stage 3 is done, because the
Composio and Slack lines are still missing; that is expected, not a failure. If the Model line
reports missing credentials, ask the operator to run `ant auth login` or to
put `ANTHROPIC_API_KEY` in `.env` themselves, then run the check again. Then:

```bash
.venv/bin/python -m helpdesk demo                # one request per route, dry run, ~30 s
.venv/bin/python -m helpdesk replay              # 100 sample requests
```

On a fresh clone, the first `replay` has no cached model responses, so it calls Claude
Haiku for every request: about 3 minutes and a few cents. Reruns use the cache and take seconds.

Compare these lines of the replay summary with the README's [Results](README.md#2-results):

| Replay line | Expect |
|---|---|
| `Routes:` | agent 48, human_review 38, workflow:address_change 14 |
| `Labelled:` | category 30/30 … route 30/30 |
| `Sensitive requests screened as non-sensitive:` | 0 |

The replay prints one latency figure for all routes, so don't compare it with the README's
per-route latency. To also check the held-out set: `replay --file sample-data/holdout.jsonl`
(about 1 minute of model calls the first time; expect route 40/40, category 35/40).

**STOP.** Report the results. Tell the operator that live runs need the accounts in Stage 3
(Composio, Google Cloud, 3 Google accounts, a GitHub repository, Slack), summarize what each
step will ask of them, and ask whether to continue. The replay needs nothing more. If `check`
printed `COMPOSIO_API_KEY comes from the shell environment`, raise it now (see Stage 3).

## Stage 3: Live accounts (operator clicks, you prepare)

Run this first and after every step that changes `.env`. It names what is still missing, never
values:

```bash
.venv/bin/python -m helpdesk check
```

If it says `COMPOSIO_API_KEY comes from the shell environment and overrides .env`, ask the
operator whether that key belongs to the Composio project they want to use. If not, they
should unset it in their shell before continuing.

| Step (README) | You do | Operator does |
|---|---|---|
| 1. Composio API key | Confirm `check` no longer lists `COMPOSIO_API_KEY` | Paste the key into `.env` (Composio dashboard: Platform, your project, API keys) |
| 2. Google Cloud OAuth client | Send them to [console.cloud.google.com](https://console.cloud.google.com) (the consent screen is now under **Google Auth Platform**: Audience, Data Access, Clients). Give them the scope `https://www.googleapis.com/auth/spreadsheets.readonly` and redirect URI `https://backend.composio.dev/api/v3/toolkits/auth/callback`; consent screen External, in Testing, with the 3 Google accounts as test users | Enable the Sheets API, create the consent screen and a Web client; keep the client ID and secret for step 3 (not for you) |
| 3. Auth configs | List the 4 configs from the README table, which also names the `.env` setting for each; write the `ac_...` IDs they give you into `.env` | Create them in Composio, Auth Configs |
| 3b. Tickets repository | Write `GITHUB_TICKETS_REPO=owner/repo` | Name the GitHub repository tickets go to (a private one is best: tickets name employees) |
| 4. Sheets | Explain: the master sheet imports `sample-data/employees.csv` in row order (approvals write by row number) and is shared with no one. There are two record sheets, for Employee A (`E1010`, `SHEET_A_ID`) and Employee B (`E1030`, `SHEET_B_ID`); each has the CSV header in row 1 and only that employee's row in row 2, on the first tab, and is shared only with that employee. Write the 3 sheet IDs into `.env` (`SHEET_ADMIN_ID` for the master) | Do it in the HR admin's Google account; give you the IDs (the part of the URL between `/d/` and `/edit`) |
| 5. Connections | Run `connect` once per row below and send the link it prints; when it prints `Set CONNECTION_..._ID=ca_...`, write that line into `.env` | Open each link within 10 minutes, signed in as that identity's account (a private window helps) |
| 6. Isolation check | Run `.venv/bin/python scripts/isolation_check.py`; expect `12/12 checks passed`. It writes `evidence/isolation_*.txt` and `.json`; don't commit them unless asked | Nothing |
| 7. Slack | Send them to [api.slack.com/apps](https://api.slack.com/apps) with `docs/slack-manifest.yaml`; write the channel IDs and `SLACK_USER_MAP` they give you | Create the app from the manifest (Socket Mode) and install it to the workspace (bot token `xoxb-`); under Basic Information → App-Level Tokens create one with `connections:write` (`xapp-`); create `#ask-hr-it` and a private `#hr-approvals` and run `/invite @helpdesk` in both; paste `SLACK_BOT_TOKEN` and `SLACK_APP_TOKEN` into `.env`; give you the channel IDs (channel details → About, `C…`) and the Slack member IDs (`U…`) of the people acting as each employee |

Step 5, one command per connection (6 sign-ins):

| Command | Sign in as |
|---|---|
| `.venv/bin/python -m helpdesk connect E1010 --config read` | Employee A's Google account |
| `.venv/bin/python -m helpdesk connect E1010 --config write` | Employee A's Google account |
| `.venv/bin/python -m helpdesk connect E1030 --config read` | Employee B's Google account |
| `.venv/bin/python -m helpdesk connect E1030 --config write` | Employee B's Google account |
| `.venv/bin/python -m helpdesk connect E1005 --config admin` | The HR admin's Google account |
| `.venv/bin/python -m helpdesk connect ticket_bot --config github` | The GitHub account that opens tickets |

`connect` waits up to 10 minutes for the sign-in. If a link expires, run the same command again.
`.venv/bin/python -m helpdesk connections <user_id>` lists a user's connected accounts (IDs and
status only).

In `SLACK_USER_MAP`, map at least E1010, E1030 and E1005 (`U…:E1010,U…:E1030,U…:E1005`). For
privileged-access approvals to work in Slack, also map someone to the IT Manager, `E1006`.

**STOP** if the isolation check is not 12/12. **STOP** when `check --model` exits 0 (every
line `ok`, credentials verified): tell the operator setup is complete and ask before starting
the bot.

## Stage 4: Run (only when the operator asks)

```bash
DRY_RUN=0 LIVE_USERS=E1010,E1030,E1005,ticket_bot .venv/bin/python -m helpdesk slack
```

Use the README's troubleshooting table for startup errors.

## Hosting on AWS AgentCore (only when the operator asks)

Follow [`deploy/agentcore/README.md`](deploy/agentcore/README.md). A dry run
needs only AWS and Slack, so Stage 3 can wait until the operator wants live calls. The operator signs
in to AWS, creates the two secrets and changes the Slack app. `deploy.sh` creates billed resources:
run it only after the operator confirms the AWS account and Region, and leave `DRY_RUN` unset (dry
run) unless they ask for a live run. Never run commands in the runtime session that approve or
reject.
