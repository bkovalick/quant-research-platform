"""A deployed strategy and the record of each rebalance it submitted."""
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any, Literal, Optional

import holidays
import pandas as pd

DeploymentStatus = Literal["pending", "active", "paused"]

# The next scheduled rebalance after a date: the first NYSE trading day of the next period.
_NYSE_HOLIDAYS = holidays.financial_holidays("NYSE")
_NEXT_PERIOD = {
    "daily": pd.offsets.BDay(1),
    "weekly": pd.offsets.Week(weekday=0),               # next Monday
    "monthly": pd.offsets.BMonthBegin(1),
    "quarterly": pd.offsets.BQuarterBegin(1, startingMonth=1),   # Jan, Apr, Jul, Oct
    "yearly": pd.offsets.BYearBegin(1),
}


def next_rebalance_date(schedule: str, after: date) -> Optional[date]:
    """The first rebalance date strictly after `after`, or None for an unknown schedule."""
    offset = _NEXT_PERIOD.get(schedule)
    if offset is None:
        return None
    candidate = pd.Timestamp(after) + offset
    while candidate.weekday() >= 5 or candidate.date() in _NYSE_HOLIDAYS:
        candidate += pd.Timedelta(days=1)
    return candidate.date()


@dataclass
class Deployment:
    """A strategy deployed to a broker account. Saved with its frozen config, so later edits
    in the Lab don't change what is live; changing it means deploying a new one."""
    name: str
    config: dict[str, Any]                   # {"market_store_config": ..., "strategies": [one strategy]}
    account: str = "alpaca-paper"
    status: DeploymentStatus = "pending"     # pending until its first orders are submitted
    schedule: str = "quarterly"
    created_at: datetime = field(default_factory=datetime.now)
    inception_date: Optional[date] = None    # first submit: performance starts here
    last_rebalance: Optional[date] = None
    next_rebalance: Optional[date] = None
    config_hash: Optional[str] = None
    git_commit: Optional[str] = None

    def is_due(self, today: date) -> bool:
        return self.status == "active" and self.next_rebalance is not None and self.next_rebalance <= today

    def to_dict(self) -> dict:
        """The deployment block of the record file (the config is stored beside it)."""
        d = asdict(self)
        d.pop("config")
        for k in ("created_at", "inception_date", "last_rebalance", "next_rebalance"):
            if d[k] is not None:
                d[k] = d[k].isoformat(timespec="seconds") if k == "created_at" else d[k].isoformat()
        return d

    @classmethod
    def from_dict(cls, block: dict, config: dict) -> "Deployment":
        def day(v):
            return date.fromisoformat(v) if v else None
        return cls(
            name=block["name"], config=config, account=block.get("account", "alpaca-paper"),
            status=block.get("status", "pending"), schedule=block.get("schedule", "quarterly"),
            created_at=datetime.fromisoformat(block["created_at"]) if block.get("created_at") else datetime.now(),
            inception_date=day(block.get("inception_date")), last_rebalance=day(block.get("last_rebalance")),
            next_rebalance=day(block.get("next_rebalance")),
            config_hash=block.get("config_hash"), git_commit=block.get("git_commit"),
        )


@dataclass
class RebalanceRecord:
    """One submitted rebalance: what the strategy wanted, what was sent, and what the broker said."""
    deployment: str
    reason: str                              # initial | scheduled | manual
    as_of: str                               # market date the targets were computed on
    computed_at: str
    submitted_at: str
    target_weights: dict[str, float]
    orders: list[dict]
    acks: list[dict] = field(default_factory=list)   # the broker's acknowledgements
    status: Literal["submitted", "partial"] = "submitted"   # partial: the broker stopped partway
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)
