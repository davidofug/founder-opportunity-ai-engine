from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


ACTIVE_STATUSES = {
    "new",
    "reviewing",
    "not_interested",
    "applied_waiting",
}

ALL_STATUSES = ACTIVE_STATUSES | {"rejected", "funded"}


@dataclass
class Opportunity:
    title: str
    url: str
    source: str
    snippet: str
    query: str
    discovered_at: datetime
    fit_score: int = 0
    fit_label: str = "low"
    reasons: list[str] = field(default_factory=list)
    deadline_hint: str = ""
    status: str = "new"
