"""Relay between Slack and the AgentCore runtime. Two Lambda functions share this file.

receive  Behind the public URL. Checks Slack's signature, queues the request and answers
         within Slack's 3 seconds. It can read the signing secret and write to the queue,
         nothing else.
deliver  Reads the queue, one request at a time and in order, and invokes the runtime.

Neither logs a request body: it holds what an employee wrote.
"""

import base64
import hashlib
import hmac
import json
import os
import time

import boto3
from botocore.config import Config

MAX_AGE_S = 300  # Slack's own limit
_clients = {}
SECRET_TTL_S = 300  # a corrected or rotated signing secret is picked up within this time
_secret = (0.0, "")


def _client(name, **kw):
    if name not in _clients:
        _clients[name] = boto3.client(name, **kw)
    return _clients[name]


def _signing_secret():
    global _secret
    if time.time() - _secret[0] > SECRET_TTL_S:
        arn = os.environ["SLACK_SIGNING_SECRET_ARN"]
        value = _client("secretsmanager").get_secret_value(SecretId=arn)["SecretString"].strip()
        _secret = (time.time(), value)
    return _secret[1]


def _signed_by_slack(timestamp, signature, body):
    if not timestamp.isdecimal() or abs(time.time() - int(timestamp)) > MAX_AGE_S:
        return False
    want = hmac.new(_signing_secret().encode(), f"v0:{timestamp}:{body}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(f"v0={want}".encode(), signature.encode())


def receive(event, _context):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    raw = event.get("body") or ""
    try:
        body = base64.b64decode(raw).decode() if event.get("isBase64Encoded") else raw
    except ValueError:
        return {"statusCode": 400}
    timestamp = headers.get("x-slack-request-timestamp", "")
    signature = headers.get("x-slack-signature", "")
    if not _signed_by_slack(timestamp, signature, body):
        return {"statusCode": 401}

    content_type = headers.get("content-type", "")
    dedup = body
    if content_type.startswith("application/json"):
        data = json.loads(body)
        if data.get("type") == "url_verification":  # Slack checking the URL when it is saved
            return {
                "statusCode": 200,
                "headers": {"content-type": "application/json"},
                "body": json.dumps({"challenge": data["challenge"]}),
            }
        dedup = data.get("event_id") or body  # the same on every Slack retry
    _client("sqs").send_message(
        QueueUrl=os.environ["QUEUE_URL"],
        MessageGroupId="helpdesk",  # one group: strictly one at a time, in order
        MessageDeduplicationId=hashlib.sha256(dedup.encode()).hexdigest(),
        MessageBody=json.dumps(
            {"timestamp": timestamp, "signature": signature, "content_type": content_type, "body": body}
        ),
    )
    return {"statusCode": 200, "body": ""}


def deliver(event, _context):
    # The read timeout is just under this function's own, so that a slow request is waited
    # for, not sent twice.
    runtime = _client("bedrock-agentcore", config=Config(read_timeout=590, retries={"mode": "standard"}))
    for record in event["Records"]:  # the batch size is 1
        try:
            r = runtime.invoke_agent_runtime(
                agentRuntimeArn=os.environ["RUNTIME_ARN"],
                runtimeSessionId=os.environ["SESSION_ID"],
                contentType="application/json",
                accept="application/json",
                payload=json.dumps({"slack": json.loads(record["body"])}).encode(),
            )
            print(json.dumps({"message_id": record["messageId"], "result": json.loads(r["response"].read())}))
        except Exception:
            # Try again soon instead of holding the queue for the full visibility timeout.
            attempt = int(record["attributes"]["ApproximateReceiveCount"])
            _client("sqs").change_message_visibility(
                QueueUrl=os.environ["QUEUE_URL"],
                ReceiptHandle=record["receiptHandle"],
                VisibilityTimeout=min(20 * attempt, 120),
            )
            raise
