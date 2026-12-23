#!/usr/bin/env python3
"""Look after a deployed helpdesk. Reads what it needs from the CloudFormation stack.

  manage.py check             is it configured? names missing settings, never values
  manage.py url               the Slack request URL
  manage.py trail [ID]        the audit record of one request (default: the latest)
  manage.py restart           stop the running session; the next message starts a new one
  manage.py failed            how many requests are waiting in the dead-letter queue

Needs boto3 (requirements-agentcore.txt), AWS credentials and AWS_REGION.
STACK_NAME overrides the stack name, as in deploy.sh.
"""

import argparse
import json
import os
import re
import sys

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

STACK = os.environ.get("STACK_NAME", "northwind-helpdesk")
LATEST = (
    "import os, sqlite3; r = sqlite3.connect(os.environ['HELPDESK_DB'])"
    ".execute('SELECT id FROM requests ORDER BY rowid DESC LIMIT 1').fetchone(); print(r[0] if r else 'none')"
)


def outputs() -> dict:
    stack = boto3.client("cloudformation").describe_stacks(StackName=STACK)["Stacks"][0]
    return {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}


def trail_command(request_id: str) -> str:
    if request_id and not re.fullmatch(r"[A-Za-z0-9_-]+", request_id):
        raise SystemExit(f"not a request ID: {request_id!r}")
    return f'python -m helpdesk trail {request_id or f"""$(python -c "{LATEST}")"""}'


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["check", "url", "trail", "restart", "failed"])
    p.add_argument("request_id", nargs="?", default="")
    args = p.parse_args(argv)

    out = outputs()
    session = {"agentRuntimeArn": out["RuntimeArn"], "runtimeSessionId": out["SessionId"]}
    # A cold start can take a while, and a second attempt would only wait for the first.
    runtime = boto3.client("bedrock-agentcore", config=Config(read_timeout=300))

    if args.command == "url":
        print(out["SlackRequestUrl"])
    elif args.command == "check":
        r = runtime.invoke_agent_runtime(
            **session, contentType="application/json", accept="application/json", payload=b'{"action": "check"}'
        )
        result = json.loads(r["response"].read())
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    elif args.command == "trail":
        code = 1
        r = runtime.invoke_agent_runtime_command(**session, body={"command": trail_command(args.request_id)})
        for event in r["stream"]:
            chunk = event.get("chunk", {})
            delta = chunk.get("contentDelta", {})
            sys.stdout.write(delta.get("stdout", ""))
            sys.stderr.write(delta.get("stderr", ""))
            code = chunk.get("contentStop", {}).get("exitCode", code)
        return code
    elif args.command == "restart":
        try:
            runtime.stop_runtime_session(**session)
            print("Stopped. The next message starts a new session.")
        except runtime.exceptions.ResourceNotFoundException:
            print("No session is running.")
    elif args.command == "failed":
        q = boto3.client("sqs").get_queue_attributes(
            QueueUrl=out["DeadLetterQueueUrl"], AttributeNames=["ApproximateNumberOfMessages"]
        )
        print(f"{q['Attributes']['ApproximateNumberOfMessages']} failed request(s) in {out['DeadLetterQueueUrl']}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (BotoCoreError, ClientError) as e:
        sys.exit(f"AWS error: {e}")
