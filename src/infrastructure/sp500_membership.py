from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]


class SP500Membership:
    """Who was in the S&P 500 and when: one row per change date, with a "tickers" column."""

    def __init__(self, snapshots: pd.DataFrame):
        self._snapshots = snapshots

    @classmethod
    def from_csv(cls, csv_path: str) -> "SP500Membership":
        """Relative paths are resolved from the repo root."""
        path = REPO_ROOT / csv_path      # an absolute csv_path replaces REPO_ROOT
        if not path.exists():
            raise FileNotFoundError(f"Ticker file not found: {path}")
        return cls(pd.read_csv(path, index_col=0, parse_dates=True).sort_index())

    def all_tickers(self) -> list[str]:
        """Every ticker that was ever a member, in order of first appearance."""
        tickers = {}
        for date, row in self._snapshots["tickers"].items():
            if isinstance(row, str):
                row = row.split(",")
            if not isinstance(row, (list, tuple)):
                raise ValueError(f"Invalid ticker list for {date}: {row!r}")
            for ticker in row:
                if not isinstance(ticker, str) or not ticker.strip():
                    raise ValueError(f"Invalid ticker for {date}: {ticker!r}")
                tickers[ticker.strip()] = None
        return list(tickers)

    def members_on(self, date: pd.Timestamp) -> set[str]:
        """Members as of the last change on or before date; empty before the first one."""
        past = self._snapshots["tickers"].loc[:date]
        return {t.strip() for t in past.iloc[-1].split(",")} if len(past) else set()
