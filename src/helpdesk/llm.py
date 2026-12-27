"""Claude models behind a provider-neutral client, with a response cache in PostgreSQL.

The same model can be reached through several providers: the Claude API
(Anthropic), Amazon Bedrock or Google Cloud Vertex AI. Bedrock and Vertex run
the model inside the customer's own cloud account, under its IAM, network and
data-processing terms. The providers are tried in order: if one is unreachable
or misconfigured, the next one gets the call. If all fail, the caller gets
ModelUnavailable and the gateway's no-model fallback applies.

The rest of the helpdesk speaks a small chat format: messages with role system,
user, assistant or tool, and assistant tool calls as
{"id", "function": {"name", "arguments"}}. This module translates that format to
the Messages API and back, so the gateway, the agent loop and the tests don't
depend on the provider.

Two rules keep multi-turn requests valid:
- Each assistant message carries the raw response blocks under "_claude", and
  they are sent back unchanged. Thinking blocks must not be dropped or edited.
- The tool list stays the same for the whole conversation. When the gateway
  withholds tools, they are still sent, with tool_choice "none".

The cache keeps the original model time, so a cached replay still reports the
latency the model actually took. Pass use_cache=False to measure fresh.
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

import anthropic

from .store import Store

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models with a server-side refusal fallback. Claude Haiku 5.5 has none: a list of
# fallback models returns a 400 there, so its requests omit the parameter.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1"}


class ModelUnavailable(Exception):
    pass


class ModelNotConfigured(Exception):
    """No Claude API credentials. Not a ModelUnavailable: a missing key should stop the
    run, not quietly turn it into a rules-only run."""


@dataclass
class ChatResult:
    message: dict[str, Any]
    model_ms: int
    prompt_tokens: int
    output_tokens: int
    cached: bool


def _strict(schema: dict) -> dict:
    """A copy of a JSON schema with additionalProperties: false on every object,
    as strict tools and structured outputs require."""
    s = copy.deepcopy(schema)

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object":
                node.setdefault("additionalProperties", False)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    walk(s)
    return s


def to_claude_tools(tools: list[dict]) -> list[dict]:
    """Function-style tool schemas to Messages API tool definitions."""
    out = []
    for t in tools:
        fn = t.get("function", t)
        out.append(
            {
                "name": fn["name"],
                "description": fn.get("description", ""),
                "input_schema": _strict(fn.get("parameters") or {"type": "object", "properties": {}}),
                "strict": True,
            }
        )
    return out


def to_claude_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """Chat-format messages to (system, messages) for the Messages API."""
    system_parts: list[str] = []
    out: list[dict] = []
    pending_ids: list[str] = []  # tool_use ids still waiting for a result, in order
    n = 0
    for m in messages:
        role = m.get("role")
        if role == "system" and not out:
            system_parts.append(m.get("content") or "")
        elif role == "assistant":
            if m.get("_claude"):
                blocks = m["_claude"]
            else:
                blocks = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": m["content"]})
                for c in m.get("tool_calls") or []:
                    fn = c.get("function", {})
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    n += 1
                    blocks.append(
                        {"type": "tool_use", "id": c.get("id") or f"call_{n}", "name": fn.get("name", ""), "input": args}
                    )
                if not blocks:
                    blocks = [{"type": "text", "text": "(no reply)"}]
            pending_ids = [b["id"] for b in blocks if b.get("type") == "tool_use"]
            out.append({"role": "assistant", "content": blocks})
        elif role == "tool":
            tid = m.get("tool_call_id") or (pending_ids[0] if pending_ids else None)
            if tid in pending_ids:
                pending_ids.remove(tid)
            block = {"type": "tool_result", "tool_use_id": tid, "content": m.get("content") or ""}
            last = out[-1] if out else None
            if last and last["role"] == "user" and isinstance(last["content"], list) and all(
                b.get("type") == "tool_result" for b in last["content"]
            ):
                last["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        elif role == "system":  # an operator message mid-conversation
            out.append({"role": "system", "content": m.get("content") or ""})
        else:
            out.append({"role": "user", "content": m.get("content") or ""})
    return "\n\n".join(system_parts), out


def from_claude(content: list[dict]) -> dict:
    """Response blocks to a chat-format assistant message."""
    text = "".join(b.get("text", "") for b in content if b.get("type") == "text")
    calls = [
        {"id": b["id"], "function": {"name": b["name"], "arguments": b.get("input") or {}}}
        for b in content
        if b.get("type") == "tool_use"
    ]
    msg: dict[str, Any] = {"role": "assistant", "content": text, "_claude": content}
    if calls:
        msg["tool_calls"] = calls
    return msg


PROVIDERS = ("anthropic", "bedrock", "vertex")
EXTRAS = {"bedrock": "anthropic[bedrock]", "vertex": "anthropic[vertex]"}


@dataclass(frozen=True)
class Provider:
    """Where a model call goes. `model` is that provider's ID for the model."""

    name: str  # one of PROVIDERS
    model: str
    region: str = ""  # bedrock: AWS region; vertex: Google Cloud region
    project: str = ""  # vertex: Google Cloud project ID

    @property
    def bedrock_messages_api(self) -> bool:
        """Bedrock has two endpoints, told apart by the model ID: anthropic.<model> is
        served by the Messages API (bedrock-mantle); IDs with a routing prefix, such as
        global.anthropic.<model>, are inference profiles for InvokeModel (bedrock-runtime)."""
        return self.name == "bedrock" and self.model.startswith("anthropic.")

    def client(self, timeout: float) -> Any:
        try:
            if self.name == "anthropic":
                return anthropic.Anthropic(timeout=timeout)
            if self.name == "bedrock":  # AWS credentials from the usual chain (IAM role, profile)
                import botocore  # noqa: F401  (the SDK imports it only on the first call)

                if self.bedrock_messages_api:
                    return anthropic.AnthropicBedrockMantle(aws_region=self.region or None, timeout=timeout)
                return anthropic.AnthropicBedrock(aws_region=self.region or None, timeout=timeout)
            if self.name == "vertex":  # Google application default credentials
                import google.auth  # noqa: F401

                return anthropic.AnthropicVertex(region=self.region, project_id=self.project, timeout=timeout)
        except ImportError as e:
            raise ModelNotConfigured(f"{self.name} needs `pip install \"{EXTRAS[self.name]}\"`") from e
        raise ModelNotConfigured(f"unknown model provider {self.name!r}; use one of {', '.join(PROVIDERS)}")


def _not_configured(p: Provider, e: Exception) -> ModelNotConfigured:
    if p.name == "anthropic":
        return ModelNotConfigured("No Claude API credentials: run `ant auth login`, or set ANTHROPIC_API_KEY in .env")
    return ModelNotConfigured(f"{p.name}: no credentials ({type(e).__name__}: {e})")


class Claude:
    def __init__(
        self,
        model: str = "",
        store: Store | None = None,
        use_cache: bool = True,
        timeout: float = 120.0,
        client: anthropic.Anthropic | None = None,
        providers: list[Provider] | None = None,
    ):
        self.providers = providers or [Provider("anthropic", model)]
        self.model = self.providers[0].model  # also the cache namespace
        self.store = store
        self.use_cache = use_cache and store is not None
        self._clients: dict[int, Any] = {0: client} if client is not None else {}
        self.timeout = timeout
        self.usage = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0}
        self.wait_ms = 0  # wall time spent waiting on uncached calls
        self.served_by: dict[str, int] = {}  # provider name -> uncached calls it answered

    def _client(self, i: int) -> Any:
        # Created on first use, so a fully cached replay needs no credentials.
        if i not in self._clients:
            self._clients[i] = self.providers[i].client(self.timeout)
        return self._clients[i]

    @property
    def client(self) -> Any:
        return self._client(0)

    def check(self) -> None:
        """Confirm the primary provider is usable, at startup rather than on the first
        message. On the Claude API this is a free Models API call; Bedrock and Vertex
        get a configuration check only (the SDK extra and a region)."""
        p = self.providers[0]
        if p.name != "anthropic":
            if not p.region:
                raise ModelNotConfigured(f"{p.name}: set its region")
            self._client(0)
            return
        try:
            self.client.models.retrieve(p.model)
        except TypeError as e:
            if "authentication" not in str(e):
                raise
            raise _not_configured(p, e) from e
        except anthropic.AnthropicError as e:
            raise ModelNotConfigured(f"Claude API check for {p.model} failed: {type(e).__name__}: {e}") from e

    def _create(self, body: dict[str, Any]) -> Any:
        """Send the request to each provider in order until one answers. A provider
        that is unreachable, overloaded or not configured passes the call on; a
        refusal does not (it's a decision about the request, not an outage)."""
        errors: list[str] = []
        only_config = True
        for i, p in enumerate(self.providers):
            b = {**body, "model": p.model}
            if p.name == "bedrock" and not p.bedrock_messages_api:
                b.pop("cache_control", None)  # InvokeModel has no automatic prompt caching
            try:
                client = self._client(i)
                if p.name == "anthropic" and p.model in FALLBACK_MODELS:
                    # on a refusal, the API retries on a fallback model in the same call
                    r = client.beta.messages.create(**b, betas=[FALLBACK_BETA], fallbacks="default")
                else:
                    r = client.messages.create(**b)
            except ModelNotConfigured as e:
                errors.append(str(e))
                continue
            except TypeError as e:  # the SDK found no credentials
                if "authentication" not in str(e):
                    raise
                errors.append(str(_not_configured(p, e)))
                continue
            except Exception as e:  # anthropic.AnthropicError, or a cloud SDK's own errors
                only_config = False
                errors.append(f"{p.name} ({type(e).__name__}): {e}")
                continue
            self.served_by[p.name] = self.served_by.get(p.name, 0) + 1
            return r
        if only_config:
            raise ModelNotConfigured("; ".join(errors))
        raise ModelUnavailable("; ".join(errors))

    def _count(self, r: ChatResult) -> ChatResult:
        self.usage["calls"] += 1
        self.usage["prompt_tokens"] += r.prompt_tokens
        self.usage["output_tokens"] += r.output_tokens
        return r

    def chat(
        self,
        messages: list[dict],
        *,
        format: dict | None = None,
        tools: list[dict] | None = None,
        allow_tools: bool = True,
        effort: str = "medium",
        max_tokens: int = 16000,
    ) -> ChatResult:
        system, msgs = to_claude_messages(messages)
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "messages": msgs,
            "output_config": {"effort": effort},
            "cache_control": {"type": "ephemeral"},
        }
        if system:
            body["system"] = system
        if format:
            body["output_config"]["format"] = {"type": "json_schema", "schema": _strict(format)}
        if tools:
            body["tools"] = to_claude_tools(tools)
            body["tool_choice"] = {"type": "auto" if allow_tools else "none"}
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

        if self.use_cache and self.store is not None:
            hit = self.store.cache_get(key)
            if hit:
                resp, ms = hit
                return self._count(
                    ChatResult(resp["message"], ms, resp.get("prompt_tokens", 0), resp.get("output_tokens", 0), True)
                )

        t0 = time.monotonic()
        r = self._create(body)
        ms = int((time.monotonic() - t0) * 1000)
        self.wait_ms += ms
        if r.stop_reason == "refusal":
            category = r.stop_details.category if r.stop_details else None
            raise ModelUnavailable(f"Claude declined the request (category: {category})")

        content = [b.to_dict(mode="json") for b in r.content]
        u = r.usage
        prompt_tokens = (u.input_tokens or 0) + (u.cache_read_input_tokens or 0) + (u.cache_creation_input_tokens or 0)
        resp = {"message": from_claude(content), "prompt_tokens": prompt_tokens, "output_tokens": u.output_tokens or 0}
        if self.use_cache and self.store is not None:
            self.store.cache_put(key, resp, ms)
        return self._count(ChatResult(resp["message"], ms, prompt_tokens, resp["output_tokens"], False))
