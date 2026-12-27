# Deploy the helpdesk to your AWS account

This guide takes you from an empty AWS account to a working HR and IT helpdesk in Slack, hosted on
Amazon Bedrock AgentCore. Employees ask in a channel; the bot answers routine questions, opens
tickets, and sends sensitive changes to a named person to approve.

**What you need:** an AWS account and a Slack workspace where you can install apps.

**What it costs:** a private PostgreSQL database and a NAT gateway run all the time, roughly $50 a
month together in `us-west-2`, plus small charges for use. [Check the current
prices](https://calculator.aws/), and [remove everything](#remove-everything) when you're done.

**It starts in dry run.** The bot answers, routes and asks for approval for real, but only logs the
calls that would change a sheet or open a ticket. All employees are
fictional. Composio, Google and GitHub accounts are needed only to [go live](#go-live-optional).

![Hosted on AWS: Slack sends signed events to API Gateway; a Lambda function checks the signature and queues each request in SQS; a second Lambda function delivers them in order to one AgentCore session running the helpdesk, which checks the signature again, calls Claude on Amazon Bedrock and, when live, Composio, keeps its state in a private Amazon RDS for PostgreSQL database, and replies to Slack directly.](architecture.svg)

**Contents:** [Deploy](#deploy) · [Demo script](#demo-script) · [Go live](#go-live-optional) ·
[Operate](#operate) · [Troubleshooting](#troubleshooting) · [Remove everything](#remove-everything) ·
[How it works](#how-it-works)

## Deploy

Run every command from the repository root, in one terminal.

### 1. Install the tools and sign in to AWS

- [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html),
  [Docker](https://docs.docker.com/get-started/get-docker/) (running) and Python 3.12+.
- An AWS identity that may create IAM roles, VPC, RDS, Lambda, API Gateway, SQS, ECR, S3, Secrets
  Manager and AgentCore resources. In a sandbox account, `AdministratorAccess` is simplest.

```bash
aws configure
export AWS_REGION=us-west-2
aws sts get-caller-identity
```

If your company uses AWS single sign-on, run `aws configure sso` instead of `aws configure`. The last
command shows the account you are signed in to: check that it is the one you mean. To use another
Region, pick one that has both AgentCore and Claude Haiku 5.5 on Bedrock.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-agentcore.txt -e .
docker compose up -d --wait
.venv/bin/python -m helpdesk db init
```

The last two commands start a local PostgreSQL, used only for the check in step 2.

On an Intel or AMD Linux machine, let Docker build ARM images once:
`docker run --privileged --rm tonistiigi/binfmt --install arm64`.

### 2. Check that your account can use Claude on Bedrock

This runs the helpdesk on your machine, in dry run, with the model on Bedrock:

```bash
MODEL_PROVIDERS=bedrock BEDROCK_MODEL=anthropic.claude-haiku-5-5 BEDROCK_REGION=$AWS_REGION \
  .venv/bin/python -m helpdesk ask --as E1010 "How many vacation days do I get?"
```

Expect `route: agent | ... | answered` and a reply that says 20 days. If it says `model
unavailable` or shows an access error, open **Amazon Bedrock → Model catalog → Claude Haiku 5.5**
in the AWS console, in the same Region, complete whatever access step it shows, and try again.

Do this even if you expect it to work. The first use of a model can start a Marketplace
subscription for the account, which the deployed bot's role isn't allowed to do.

### 3. Create the Slack app

1. At [api.slack.com/apps](https://api.slack.com/apps): **Create New App → From a manifest**, choose
   the workspace, and paste [`docs/slack-manifest.yaml`](../../docs/slack-manifest.yaml).
2. **Install App → Install to Workspace.** Copy the bot token (`xoxb-…`).
3. **Basic Information → App Credentials.** Copy the **Signing Secret**.
4. In Slack, create a public channel `#ask-hr-it` and a private channel `#hr-approvals`. Run
   `/invite @helpdesk` in both.
5. Copy each channel's ID (channel name → **About**, at the bottom: `C…`) and your member ID
   (your profile → **⋮ → Copy member ID**: `U…`).

Already running this bot locally? Create a second app and separate channels for AWS. Otherwise
step 6 disconnects the local bot.

### 4. Store the settings in AWS

Create `.env.agentcore` (git-ignored) in an editor, with your values:

```bash
SLACK_BOT_TOKEN=xoxb-...
SLACK_HELPDESK_CHANNEL=C...
SLACK_APPROVALS_CHANNEL=C...
SLACK_USER_MAP=U...:E1005
```

`SLACK_USER_MAP` says which sample employee each Slack user is. Choose one:

| Who is in the demo | `SLACK_USER_MAP` |
|---|---|
| **Just you** | `U_YOU:E1005`. You are Malik Moreau, Head of People: you ask, and you approve |
| **Two people** (better) | `U_THEM:E1010,U_YOU:E1005`. They are Arjun Patel, Support Engineer, who asks; you approve |

Store it in AWS Secrets Manager:

```bash
aws secretsmanager create-secret --name northwind-helpdesk/env --secret-string file://.env.agentcore
```

Then the signing secret, separately. Run this line on its own, paste the secret (it won't show) and
press Enter:

```bash
read -rs SIGNING
```

```bash
aws secretsmanager create-secret --name northwind-helpdesk/slack-signing-secret --secret-string "$SIGNING"
unset SIGNING
```

### 5. Deploy

This creates AWS resources that are billed to your account until you
[remove them](#remove-everything).

```bash
deploy/agentcore/deploy.sh
```

It builds the image, uploads it, creates the `northwind-helpdesk` stack, and then creates the tables
in the new database. The first time, allow 15 to 20 minutes, mostly for the database. Then:

```bash
.venv/bin/python deploy/agentcore/manage.py check
```

Expect `"ok": true` and `"mode": "dry run"`. Composio settings are listed as missing; that is fine
in dry run.

### 6. Connect Slack

```bash
.venv/bin/python deploy/agentcore/manage.py url
```

In the Slack app's settings:

1. **Socket Mode:** turn it off.
2. **Event Subscriptions:** paste the URL as the **Request URL**, wait for *Verified*, and check that
   `message.channels` is listed under bot events. **Save Changes**.
3. **Interactivity & Shortcuts:** paste the same URL. **Save Changes**.
4. If Slack shows a banner asking you to reinstall the app, do it.

Now post `How many vacation days do I get?` in `#ask-hr-it`. The first reply takes longer, because
AWS is starting the bot. When it answers in the thread, you're done.

## Demo script

About 10 minutes. **Before you start:** post one question to warm the bot up (it stops after 15
quiet minutes), and open `#ask-hr-it`, `#hr-approvals` and a terminal side by side.

Tell the audience that it's a dry run: replies say "done", but nothing outside Slack changes. The
wording of answers varies; the route doesn't.

| # | Post in `#ask-hr-it` | What happens | The point |
|---|---|---|---|
| 1 | `How many vacation days do I get?` | Answers in the thread: 20 days, up to 5 carried over | The agent answers from company policy |
| 2 | `Can I expense a taxi home if I work late?` | Says it doesn't know and passes it to the People team | When the policies don't cover a question, it hands off |
| 3 | `What's my job title in the system?` | Answers by direct message | It reads only the asker's own record, and keeps personal answers private |
| 4 | `My laptop won't charge. Can you open a ticket?` | Opens an IT ticket (logged only) | It takes a routine action by itself |
| 5 | `I moved. My new home address is 12 Test Street, Portland, OR 97201.` | Confirms by direct message | A fixed workflow, not the model, makes this change |
| 6 | `Please update Marcus Kim's title to Staff Engineer` | "Sent for review", and a card appears in `#hr-approvals` | Sensitive changes wait for a named person. **Don't approve it yet** |

**7. The approval survives a restart.** With the card still open, throw the running bot away:

```bash
.venv/bin/python deploy/agentcore/manage.py restart
```

*With two people:* have the employee, added to `#hr-approvals`, click **Approve** first. It is
refused, and the card says why. Then click **Approve** as the Head of People. A new bot starts,
picks the request up where it stopped, runs exactly the call on the card, and tells the requester
by direct message.

**8. Everything is on record.** Show the audit trail of the latest request: who asked, how it was
routed, who approved it, and each call with the identity it ran as.

```bash
.venv/bin/python deploy/agentcore/manage.py trail
```

**9. Unsigned requests are refused.** Post to the public URL without Slack's signature:

```bash
curl -s -o /dev/null -w '%{http_code}\n' -X POST -d '{}' \
  "$(.venv/bin/python deploy/agentcore/manage.py url)"
```

It prints `401`.

**Worth saying.** Everything runs in your own AWS account, with the model on Bedrock. IAM replaces both
the model API key and the database password. The database is private, and the bot can add to the audit
log but not change it. The bot itself stops when nobody is asking. To replay the script, post the
messages again.

## Go live (optional)

Live calls change real Google Sheets and open real GitHub issues.

1. Follow [Connect the live accounts](../../README.md#connect-the-live-accounts), steps 1–6, using
   `.env`. Add the Slack lines from `.env.agentcore` to it. With `E1005` alone you can approve
   changes, but the connected employees are `E1010` and `E1030`, so map someone to those.
2. Upload it and deploy with live calls on for the connected identities:

   ```bash
   aws secretsmanager put-secret-value --secret-id northwind-helpdesk/env --secret-string file://.env
   DRY_RUN=0 LIVE_USERS=E1010,E1030,E1005,ticket_bot deploy/agentcore/deploy.sh
   .venv/bin/python deploy/agentcore/manage.py restart
   .venv/bin/python deploy/agentcore/manage.py check
   ```

   Expect `"mode": "live"` and `"ok": true`.

To return to dry run: `DRY_RUN=1 deploy/agentcore/deploy.sh`, then `manage.py restart`.

`DRY_RUN`, `LIVE_USERS`, `MODEL_PROVIDERS`, `BEDROCK_*`, `DATABASE_*` and `AWS_*` inside the uploaded
file are ignored; the stack sets them.

## Operate

| To | Do |
|---|---|
| Release new code | `deploy.sh`, which also updates the tables, then `manage.py restart`. Settings you don't pass keep their value |
| Change a Slack or Composio setting | `aws secretsmanager put-secret-value …` as above, then `manage.py restart` |
| See one request | `manage.py trail slack_1700000000_000100` (the message's timestamp) |
| Find failed requests | `manage.py failed`. Read their `trail` before redoing one by hand: a request that stopped midway is never retried, because it may already have changed something |
| Use the Claude API instead of Bedrock | Add `ANTHROPIC_API_KEY` to the secret and deploy with `MODEL_PROVIDERS=anthropic` |

Without a restart, a running session keeps the old code and settings until it has been idle for 15
minutes, or for up to 8 hours. A restart cuts off a request in progress, so pick a quiet moment.
Nothing alerts you to failed requests, so check `manage.py failed`, or add an alarm on the dead-letter
queue.

> [!WARNING]
> `manage.py trail` uses `bedrock-agentcore:InvokeAgentRuntimeCommand`. That permission is
> administrator access to the helpdesk: it can read the whole database and approve as anyone.
> Give it to operators only.

## Troubleshooting

Logs are in CloudWatch: `/aws/bedrock-agentcore/runtimes/…` for the bot, and
`/aws/lambda/northwind-helpdesk-…` for `ReceiveFunction` (from Slack) and `DeliverFunction` (to the bot).

| Symptom | Fix |
|---|---|
| `deploy.sh`: `Secret … is missing` | Do step 4 in the same Region as `AWS_REGION` |
| The stack fails with `backup retention period exceeds the maximum available to free tier customers` | The AWS free plan allows 1 day of backups: delete the failed stack, then run `DATABASE_BACKUP_DAYS=1 deploy/agentcore/deploy.sh` |
| `deploy.sh`: `exec format error` while building | Run the `binfmt` command in step 1 |
| The stack fails | `aws cloudformation describe-stack-events --stack-name northwind-helpdesk --query "StackEvents[?contains(ResourceStatus,'FAILED')].[LogicalResourceId,ResourceStatusReason]" --output table`. After a failed first deploy, delete the stack before trying again |
| `deploy.sh`: `The database migration failed` | Read the log of `MigrateFunction` in CloudWatch, then run `deploy.sh` again; it is safe to repeat |
| `check` lists `database` | The migration hasn't run, or the runtime can't reach the database: run `deploy.sh` again and look for its migration line |
| `check` returns `"ok": false` | Fix the settings it names in the secret, then `manage.py restart` |
| Slack can't verify the URL | The signing secret is wrong or from another app. Correct it with `aws secretsmanager put-secret-value --secret-id northwind-helpdesk/slack-signing-secret --secret-string …`, wait 5 minutes for the relay to reload it, run `manage.py restart`, and try again |
| No reply at all | Is the bot invited to the channel? Is Socket Mode off? Does `ReceiveFunction` log a request? |
| "Your Slack account isn't linked" | Add your member ID to `SLACK_USER_MAP` |
| `ConfigError` or `ModelNotConfigured` in the bot's log | Run `manage.py check`, and repeat step 2 |
| Every question is handed off or sent for review | The model can't be reached: repeat step 2, and look for access errors in the bot's log |
| Buttons do nothing | The Interactivity URL isn't set (step 6) |
| The bot answers twice | Two apps are in the channel, one local and one on AWS |

## Remove everything

Deleting the stack keeps a final snapshot of the database, with the audit log. **The last block
deletes that snapshot, the images and the secrets for good.**

```bash
DB=$(aws cloudformation describe-stacks --stack-name northwind-helpdesk \
  --query "Stacks[0].Outputs[?OutputKey=='DatabaseId'].OutputValue" --output text); echo "$DB"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)

aws cloudformation delete-stack --stack-name northwind-helpdesk
aws cloudformation wait stack-delete-complete --stack-name northwind-helpdesk
```

```bash
for snap in $(aws rds describe-db-snapshots --db-instance-identifier "$DB" --snapshot-type manual \
  --query "DBSnapshots[].DBSnapshotIdentifier" --output text); do
  aws rds delete-db-snapshot --db-snapshot-identifier "$snap"
done
aws ecr delete-repository --repository-name northwind-helpdesk --force
aws s3 rb "s3://northwind-helpdesk-deploy-$ACCOUNT-$AWS_REGION" --force
for s in env slack-signing-secret; do
  aws secretsmanager delete-secret --secret-id "northwind-helpdesk/$s" --force-delete-without-recovery
done
```

If the stack can't delete a subnet or security group, AgentCore is still releasing its network
interface: wait a while and delete the stack again. Delete the Slack app at
[api.slack.com/apps](https://api.slack.com/apps).

## How it works

Amazon Bedrock plays two separate parts. **AgentCore Runtime** hosts the agent itself: the whole
helpdesk runs there as a container. **Bedrock's model service** hosts Claude, which the helpdesk
calls when it needs the model. Each can be used without the other.

The numbers match the diagram at the top.

1. **Slack** sends each message or button click to your stack's public URL.
2. **`receive`** checks Slack's signature, puts the request in the queue and answers Slack right away.
3. **`deliver`** takes one request at a time, in order, and invokes the AgentCore runtime.
4. The **AgentCore adapter** checks the signature again and refuses a request it has already handled.
5. The **helpdesk**, the same code as in a local run, handles it and replies to Slack directly.

| Choice | Why |
|---|---|
| Slack HTTP events, not Socket Mode | AgentCore runs on request and stops when idle, so it can't hold a Socket Mode connection |
| A queue in between | Slack wants an answer in 3 seconds; a cold start plus the agent takes longer |
| One fixed session | One session is one microVM and one process, so requests are handled one at a time and in order |
| PostgreSQL on Amazon RDS, not AgentCore session storage | Session storage is wiped on every update; the audit log and pending approvals must survive |
| Private subnets and a NAT gateway | The database gets no public address; the bot still reaches Slack, Bedrock and Composio |
| IAM sign-in to the database | The bot has no database password to store, leak or rotate |
| A separate migration function | Only it can read the administrator's password; the running bot can't change tables or the audit log |
| Two secrets | The public function can read the signing secret but not the Composio key |

Security details are in [`SECURITY.md`](../../SECURITY.md#hosted-on-amazon-bedrock-agentcore).
