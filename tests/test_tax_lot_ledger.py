from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from domain.portfolio.portfolio import Portfolio
from domain.portfolio.tax_lot_ledger import TaxLotLedger
from models.rebalance_solution import RebalanceSolution

TICKERS = ["AAA", "BBB", "CCC", "DDD", "EEE"]


def _ledger_weights(ledger: TaxLotLedger) -> pd.Series:
    lots = ledger.tax_lots
    held = lots.groupby("Ticker")["CurrentValue"].sum() if not lots.empty else pd.Series(dtype=float)
    return (held / ledger.nav).reindex(TICKERS).fillna(0.0)


def _simulate(seed: int, n_days: int = 400, rebalance_every: int = 5, optimizer_sells: bool = True):
    """Drift a portfolio through random prices, rebalancing to random targets, and yield the
    ledger and portfolio after every rebalance."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2020-01-01", periods=n_days)
    returns = pd.DataFrame(rng.normal(0.0004, 0.02, (n_days, len(TICKERS))), index=dates, columns=TICKERS)
    returns.iloc[0] = 0.0
    prices = 100 * (1 + returns).cumprod()
    market_state = SimpleNamespace(investment_prices=prices)

    weights = np.full(len(TICKERS), 1 / len(TICKERS))
    portfolio = Portfolio()
    portfolio.initialize(dates, np.array(TICKERS), weights)
    ledger = TaxLotLedger()
    ledger.initialize(market_state, portfolio, cursor=0)

    for cursor in range(1, n_days):
        weights = portfolio.drift(weights, returns.iloc[cursor].to_numpy(), cursor)
        if cursor % rebalance_every:
            continue
        ledger.mark_to_market(market_state, portfolio, cursor)
        drifted = pd.Series(weights, index=TICKERS)

        # Ledger must already agree with the drifted portfolio before anything trades.
        assert np.allclose(_ledger_weights(ledger), drifted, atol=1e-9)

        target = rng.dirichlet(np.ones(len(TICKERS)))
        sells = {}
        if optimizer_sells:  # emulate the optimizer picking lots for (part of) each reduction
            lots = ledger.tax_lots
            for ticker in drifted.index[target < drifted.values]:
                ticker_lots = lots[lots["Ticker"] == ticker]
                share = rng.uniform(0.0, 1.0)
                to_sell = (drifted[ticker] - target[TICKERS.index(ticker)]) * share * ledger.nav
                for lot_id, value in ticker_lots["CurrentValue"].items():
                    take = min(value, to_sell)
                    if take <= 0:
                        break
                    sells[lot_id] = take / value
                    to_sell -= take

        portfolio.apply(target, weights, cursor)
        ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(
            target_weights=pd.Series(target, index=TICKERS), sell_allocations=sells,
            realized_tax_cost=0.0, tracking_error=None), cursor)
        weights = target
        yield ledger, portfolio, cursor


@pytest.mark.parametrize("optimizer_sells", [True, False])
def test_ledger_tracks_portfolio_weights_and_nav(optimizer_sells):
    for ledger, portfolio, cursor in _simulate(seed=7, optimizer_sells=optimizer_sells):
        assert np.allclose(_ledger_weights(ledger), portfolio.weights[cursor], atol=1e-9)
        nav = 1_000_000_000 * (1 + portfolio.returns[1:cursor + 1]).prod()
        assert ledger.nav == pytest.approx(nav, rel=1e-12)


def test_same_month_buys_share_one_lot_per_ticker():
    for ledger, _, _ in _simulate(seed=3, rebalance_every=5):
        lots = ledger.tax_lots
        month = lots["AcquisitionDate"].dt.to_period("M")
        assert not lots.assign(month=month).duplicated(["Ticker", "month"]).any()
    # ~19 months of weekly rebalances: at most one lot per ticker per month survives.
    assert len(ledger.tax_lots) <= len(TICKERS) * 20


def test_realized_tax_is_booked_and_lowest_tax_lots_are_sold_first():
    # Jan buy, then a Feb top-up: different months, so they stay separate lots.
    dates = pd.DatetimeIndex(["2020-01-31", "2020-02-03", "2020-02-04"])
    prices = pd.DataFrame({"AAA": [100.0, 150.0, 150.0]}, index=dates)
    market_state = SimpleNamespace(investment_prices=prices)
    portfolio = Portfolio()
    portfolio.initialize(dates, np.array(["AAA"]), np.array([0.5]))
    ledger = TaxLotLedger()
    ledger.initialize(market_state, portfolio, cursor=0)          # lot 0: bought at 100

    weights = portfolio.drift(np.array([0.5]), np.array([0.5]), 1)  # AAA +50%
    portfolio.apply(np.array([1.0]), weights, 1)                     # top up -> lot 1 at 150
    ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(
        pd.Series([1.0], index=["AAA"]), {}, 0.0, None), 1)
    assert ledger.realized_tax == 0.0

    portfolio.apply(np.array([0.65]), np.array([1.0]), 2)            # trim with no lot choice
    ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(
        pd.Series([0.65], index=["AAA"]), {}, 0.0, None), 2)
    lots = ledger.tax_lots
    # The zero-gain lot bought at 150 is sold first, so nothing is realized yet.
    assert ledger.realized_tax == pytest.approx(0.0, abs=1e-6)
    assert sorted(lots["AcquisitionPrice"].round(6)) == [100.0, 150.0]
    assert len(lots) == 2

def test_apply_rebalance_returns_the_tax_it_realized_as_a_fraction_of_nav():
    dates = pd.DatetimeIndex(["2020-01-31", "2021-03-01"])
    prices = pd.DataFrame({"AAA": [100.0, 200.0]}, index=dates)
    market_state = SimpleNamespace(investment_prices=prices)
    portfolio = Portfolio()
    portfolio.initialize(dates, np.array(["AAA"]), np.array([1.0]))
    ledger = TaxLotLedger()
    ledger.initialize(market_state, portfolio, cursor=0)            # bought at 100
    weights = portfolio.drift(np.array([1.0]), np.array([1.0]), 1)   # doubles; held over a year
    portfolio.apply(np.array([0.5]), weights, 1)                     # sell half
    tax = ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(
        pd.Series([0.5], index=["AAA"]), {}, 0.0, None), 1)
    # Half of NAV sold, half of it gain, at the 20% long-term rate: 0.5 * 0.5 * 0.2 = 5% of NAV.
    assert tax == pytest.approx(0.05)
    assert tax == pytest.approx(ledger.realized_tax / ledger.nav)


def _two_stock_ledger(prices_after: list):
    """AAA and BBB bought at 100 on 2020-01-31, half the portfolio each; prices move to prices_after."""
    dates = pd.DatetimeIndex(["2020-01-31", "2021-03-01", "2021-04-01"])
    prices = pd.DataFrame({"AAA": [100.0, prices_after[0], prices_after[0]],
                           "BBB": [100.0, prices_after[1], prices_after[1]]}, index=dates)
    market_state = SimpleNamespace(investment_prices=prices)
    portfolio = Portfolio()
    portfolio.initialize(dates, np.array(["AAA", "BBB"]), np.array([0.5, 0.5]))
    ledger = TaxLotLedger()
    ledger.initialize(market_state, portfolio, cursor=0)
    moves = np.array(prices_after) / 100.0 - 1.0
    weights = portfolio.drift(np.array([0.5, 0.5]), moves, 1)
    return market_state, portfolio, ledger, weights


def _rebalance(market_state, portfolio, ledger, target, prev, cursor):
    portfolio.apply(target, prev, cursor)
    return ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(
        pd.Series(target, index=["AAA", "BBB"]), {}, 0.0, None), cursor)


def test_gains_and_losses_in_one_rebalance_are_netted_across_stocks():
    market_state, portfolio, ledger, w = _two_stock_ledger([200.0, 50.0])   # AAA doubles, BBB halves
    _rebalance(market_state, portfolio, ledger, w * 0.5, w, 1)              # sell half of each
    # Gain $250M on AAA, loss $125M on BBB, both long-term (20%): tax on the net $125M only.
    assert ledger.realized_tax == pytest.approx(0.2 * 125e6)
    assert ledger.tax_credit == pytest.approx(0.0)


def test_unused_losses_carry_forward_to_later_gains():
    market_state, portfolio, ledger, w = _two_stock_ledger([200.0, 50.0])
    target = np.array([w[0], 0.0])                                           # sell all of BBB: loss only
    assert _rebalance(market_state, portfolio, ledger, target, w, 1) == 0.0
    assert ledger.tax_credit == pytest.approx(0.2 * 250e6)                   # $250M loss at 20%
    w2 = portfolio.drift(target, np.array([0.0, 0.0]), 2)
    _rebalance(market_state, portfolio, ledger, w2 * np.array([0.5, 0.0]), w2, 2)   # sell half of AAA: $250M gain
    assert ledger.realized_tax == pytest.approx(0.0)                         # fully offset by the credit
    assert ledger.tax_credit == pytest.approx(0.0)


def test_trimming_a_position_sells_its_loss_lots_first():
    dates = pd.DatetimeIndex(["2020-01-31", "2020-03-02", "2021-04-01"])
    prices = pd.DataFrame({"AAA": [100.0, 200.0, 150.0]}, index=dates)
    market_state = SimpleNamespace(investment_prices=prices)
    portfolio = Portfolio()
    portfolio.initialize(dates, np.array(["AAA"]), np.array([0.5]))
    ledger = TaxLotLedger()
    ledger.initialize(market_state, portfolio, cursor=0)                     # lot at 100
    w = portfolio.drift(np.array([0.5]), np.array([1.0]), 1)
    portfolio.apply(np.array([1.0]), w, 1)                                   # top up: lot at 200
    ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(pd.Series([1.0], index=["AAA"]), {}, 0.0, None), 1)
    w = portfolio.drift(np.array([1.0]), np.array([-0.25]), 2)               # 150: lot@100 gains, lot@200 loses
    portfolio.apply(np.array([0.7]), w, 2)                                   # sell $338M; the loss lot holds $375M
    ledger.apply_rebalance(market_state, portfolio, RebalanceSolution(pd.Series([0.7], index=["AAA"]), {}, 0.0, None), 2)
    lots = ledger.tax_lots
    assert ledger.realized_tax == 0.0                                        # only the losing lot was sold
    assert ledger.tax_credit > 0
    assert 100.0 in set(lots["AcquisitionPrice"].round(6))

