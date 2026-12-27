"""Stand-ins for enterprise systems this prototype isn't connected to.

Each returns sample data in the shape a real integration would. To replace one, call the
real system through Access.call() in gateway/access.py, so it is authorized and audited.
"""

from __future__ import annotations

import csv
from functools import cache

from .config import DATA_DIR


@cache
def _pto() -> dict[str, int]:
    with open(DATA_DIR / "pto_balances.csv", newline="") as f:
        return {r["employee_id"]: int(r["days_left"]) for r in csv.DictReader(f)}


def pto_days_left(employee_id: str) -> int | None:
    """Stands in for the HR system's time-off balance. None for contractors, who have no PTO."""
    return _pto().get(employee_id)
