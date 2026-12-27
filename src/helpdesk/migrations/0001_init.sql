-- Working state: what the helpdesk needs to carry a request to its end.
CREATE SCHEMA helpdesk;

CREATE TABLE helpdesk.requests (
  id           text PRIMARY KEY,
  source       text NOT NULL,
  channel      text,
  employee_id  text,
  slack_handle text,
  received_at  text,                -- as sent, keeping the sender's UTC offset
  text         text NOT NULL,
  label        jsonb,               -- expected answer, for sample requests only
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON helpdesk.requests (created_at);

CREATE TABLE helpdesk.outcomes (
  request_id       text PRIMARY KEY,
  route            text NOT NULL,
  category         text,
  sensitive        boolean NOT NULL,
  agreed           boolean NOT NULL,
  router           jsonb NOT NULL,
  reply_visibility text,
  reply_text       text,
  approval_id      text,
  result           text,
  latency_ms       integer,
  model_ms         integer,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE helpdesk.approvals (
  id           text PRIMARY KEY,
  request_id   text NOT NULL,
  kind         text NOT NULL,
  approver_id  text NOT NULL,
  requested_by text NOT NULL,
  subject_id   text,
  summary      text NOT NULL,
  payload      jsonb NOT NULL,
  status       text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'approved', 'rejected', 'executed', 'failed', 'acknowledged')),
  decided_by   text,
  decided_at   timestamptz,
  reason       text,
  result       text,
  created_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (status = 'pending' OR decided_by IS NOT NULL)
);
CREATE INDEX ON helpdesk.approvals (request_id);
CREATE INDEX ON helpdesk.approvals (created_at) WHERE status = 'pending';

-- Agent loops paused on an approval. "messages" is json, not jsonb: the conversation
-- goes back to the model exactly as it was.
CREATE TABLE helpdesk.agent_runs (
  approval_id  text PRIMARY KEY,
  request_id   text NOT NULL,
  messages     json NOT NULL,
  facts        jsonb NOT NULL,
  screen       jsonb NOT NULL,
  pending_tool boolean NOT NULL,
  status       text NOT NULL CHECK (status IN ('paused', 'resumed')),
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON helpdesk.agent_runs (request_id);

-- One row per Slack message, claimed before it is handled, so a repeat is dropped.
CREATE TABLE helpdesk.deliveries (
  key        text PRIMARY KEY,
  status     text NOT NULL CHECK (status IN ('started', 'done', 'failed')),
  created_at timestamptz NOT NULL DEFAULT now()
);

-- The audit log. The application role may add to it and read it, never change it.
CREATE SCHEMA audit;

CREATE TABLE audit.tool_calls (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id    text,
  approval_id   text,
  acting_user   text,
  composio_user text,
  tool          text NOT NULL,
  args          jsonb NOT NULL,
  mode          text,
  status        text NOT NULL,
  log_id        text,
  error         text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit.tool_calls (request_id);
CREATE INDEX ON audit.tool_calls (approval_id);

CREATE TABLE audit.events (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id  text,
  approval_id text,
  actor       text NOT NULL,
  event       text NOT NULL,
  detail      jsonb NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON audit.events (request_id);

-- Model responses, reused by replays. Safe to empty.
CREATE SCHEMA cache;

CREATE TABLE cache.llm_responses (
  key        text PRIMARY KEY,
  response   json NOT NULL,
  model_ms   integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
