import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from domain.market_state import MarketState
from infrastructure.sp500_membership import SP500Membership
from models.market_config import MarketStateConfig


@pytest.fixture
def membership(tmp_path):
    path = tmp_path / "historical.csv"
    path.write_text(
        'date,tickers\n2020-01-01,"AAPL, MSFT,AAPL"\n'
        '2020-02-03,"MSFT,NVDA"\n',
        encoding="utf-8",
    )
    return SP500Membership.from_csv(str(path))


def test_all_tickers_from_csv_are_distinct(membership):
    assert membership.all_tickers() == ["AAPL", "MSFT", "NVDA"]


def test_all_tickers_accepts_lists_and_empty_dataframe():
    snapshots = pd.DataFrame({"tickers": [["AAPL", "MSFT"], ["MSFT", "NVDA"]]})
    assert SP500Membership(snapshots).all_tickers() == ["AAPL", "MSFT", "NVDA"]
    assert SP500Membership(snapshots.iloc[:0]).all_tickers() == []


@pytest.mark.parametrize("row", [None, float("nan"), ["AAPL", None], "AAPL,,MSFT"])
def test_all_tickers_rejects_invalid_entries(row):
    with pytest.raises(ValueError, match="Invalid ticker"):
        SP500Membership(pd.DataFrame({"tickers": [row]})).all_tickers()


def test_members_on_uses_the_last_change_on_or_before_the_date(membership):
    assert membership.members_on(pd.Timestamp("2019-12-31")) == set()
    assert membership.members_on(pd.Timestamp("2020-02-02")) == {"AAPL", "MSFT"}
    assert membership.members_on(pd.Timestamp("2020-02-03")) == {"MSFT", "NVDA"}


def test_market_state_only_trades_index_members_plus_explicit_tickers(membership):
    dates = pd.bdate_range("2020-01-01", "2020-03-31")
    prices = pd.DataFrame(100.0, index=dates, columns=["AAPL", "MSFT", "NVDA", "GLD"])
    state = MarketState(
        SimpleNamespace(prices=prices, sp500_membership=membership),
        MarketStateConfig.from_dict({
            "market_frequency": "d", "lookback_window_key": "1w",
            "investment_universe": ["GLD"], "include_sp500_members": True,
        }),
    )

    def tradable(date):
        mask = state.tradable(dates.get_loc(date))
        return set(mask.index[mask])

    assert tradable("2020-01-31") == {"AAPL", "MSFT", "GLD"}
    assert tradable("2020-02-03") == {"MSFT", "NVDA", "GLD"}
