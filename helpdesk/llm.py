"""Local model through Ollama's /api/chat, with a response cache in SQLite.

The cache keeps the original model time, so a cached replay still reports the
latency the model actually took. Pass use_cache=False to measure fresh.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any

import httpx

from .store import Store


class ModelUnavailable(Exception):
    pass


@dataclass
class ChatResult:
    message: dict[str, Any]
    model_ms: int
    prompt_tokens: int
    output_tokens: int
    cached: bool


class Ollama:
    def __init__(
        self,
        host: str,
        model: str,
        store: Store | None = None,
        use_cache: bool = True,
        timeout: float = 120.0,
    ):
        self.host = host.rstrip("/")
        self.model = model
        self.store = store
        self.use_cache = use_cache and store is not None
        self.http = httpx.Client(timeout=timeout)
        self.usage = {"calls": 0, "prompt_tokens": 0, "output_tokens": 0}
        self.wait_ms = 0  # wall time spent waiting on uncached calls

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
        temperature: float = 0.0,
    ) -> ChatResult:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "options": {"temperature": temperature, "seed": 7},
        }
        if format:
            body["format"] = format
        if tools:
            body["tools"] = tools
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

        if self.use_cache and self.store is not None:
            hit = self.store.cache_get(key)
            if hit:
                resp, ms = hit
                return self._count(
                    ChatResult(
                        resp["message"], ms, resp.get("prompt_eval_count", 0), resp.get("eval_count", 0), True
                    )
                )

        t0 = time.monotonic()
        try:
            r = self.http.post(f"{self.host}/api/chat", json=body)
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ModelUnavailable(f"Ollama at {self.host}: {e}") from e
        resp = r.json()
        self.wait_ms += int((time.monotonic() - t0) * 1000)
        ms = int(resp.get("total_duration", 0) / 1e6) or int((time.monotonic() - t0) * 1000)
        if self.use_cache and self.store is not None:
            self.store.cache_put(key, resp, ms)
        return self._count(
            ChatResult(
                resp["message"], ms, resp.get("prompt_eval_count", 0), resp.get("eval_count", 0), False
            )
        )
