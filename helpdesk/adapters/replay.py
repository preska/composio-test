"""Replay adapter: requests.jsonl -> Envelope."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from ..config import DATA_DIR
from ..envelope import Envelope


def read(path: Path = DATA_DIR / "requests.jsonl", ids: set[str] | None = None) -> Iterator[Envelope]:
    with open(path) as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if ids and r["id"] not in ids:
                continue
            yield Envelope(
                request_id=r["id"],
                source="replay",
                channel=r.get("channel", ""),
                employee_id=r["employee_id"],
                slack_handle=r.get("slack_handle", ""),
                received_at=r["received_at"],
                text=r["text"],
                label=r.get("label"),
            )
