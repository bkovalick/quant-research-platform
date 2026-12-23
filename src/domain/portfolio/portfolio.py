import logging
from typing import Optional

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)

class Portfolio:
    """Portfolio class that houses weights, returns, and turnover calculations.

    transaction_cost is the cost per dollar traded on one side (0.003 = 30 bps), the same
    convention the optimizer's penalty uses. Trading into or out of cash is free.
    """
    def __init__(self,
                 financing_rate: float = 0.0,
                 periods_per_year: int = 252,
                 transaction_cost: float = 0.0,
                 cash_index: Optional[int] = None):
        self.dates = None
        self.tickers = None
        self.weights = None
        self.returns = None
        self.turnover = None
        self.trades = None
        self.financing = None
        self.trading_costs = None
        self.taxes = None
        self.financing_rate = financing_rate
        self.periods_per_year = periods_per_year
        self.transaction_cost = transaction_cost
        self.cash_index = cash_index

    def initialize(self, dates: pd.DatetimeIndex, tickers: np.ndarray, initial_weights: np.ndarray):
        """Initialize portfolio with rebalance problem and price data."""
        if len(initial_weights) == 0:
            raise ValueError("price_data is empty—cannot initialize portfolio weights.")
  
        self.dates = pd.DatetimeIndex(dates)
        self.tickers = pd.Index(tickers)
        self.weights = np.zeros((len(dates), len(tickers)), dtype=float)
        self.weights[0] = initial_weights
        self.returns = np.zeros(len(dates), dtype=float)
        self.turnover = np.zeros(len(dates), dtype=float)
        self.financing = np.zeros(len(dates), dtype=float)
        self.trading_costs = np.zeros(len(dates), dtype=float)
        self.taxes = np.zeros(len(dates), dtype=float)   # realized tax per rebalance, fraction of NAV; not deducted from returns
        self.trades = {0: np.asarray(initial_weights, dtype=float)} # row 0 is the init allocation, not charged.

    def weights_at(self, cursor: int) -> pd.Series:
        """Weights at `cursor`, labelled by ticker."""
        return pd.Series(self.weights[cursor], index=self.tickers, dtype=float)

    def apply(self, target_weights: np.ndarray, prev_weights: np.ndarray, cursor: int) -> None:
        """Updates weights and turnover, and charges trading costs against this period's return."""
        trades = np.asarray(target_weights, dtype=float) - np.asarray(prev_weights, dtype=float)
        turnover = np.sum(np.abs(trades)) / 2
        self.weights[cursor] = target_weights
        self.turnover[cursor] = turnover
        self.trades[cursor] = trades

        cost = self.transaction_cost * self._traded_notional(trades)
        if cost > 0.0:
            self.returns[cursor] = (1.0 + self.returns[cursor]) * (1.0 - cost) - 1.0
            self.trading_costs[cursor] += cost

    def drift(self, prev_weights: np.ndarray, asset_returns: np.ndarray, cursor: int) -> np.ndarray:
        """ Updates weights, returns, and financing."""
        asset_returns = np.asarray(asset_returns, dtype=float)
        missing = ~np.isfinite(asset_returns)
        if missing.any():
            held = missing & (np.abs(prev_weights) > 1e-12)
            if held.any():
                logger.warning("No price at cursor %s for held assets %s; carrying at last price",
                               cursor, list(self.tickers[held]))
            asset_returns = np.where(missing, 0.0, asset_returns)
        gross_return = np.sum(prev_weights * asset_returns)

        borrowed = max(np.sum(prev_weights) - 1.0, 0.0)
        financing_cost = borrowed * self.financing_rate / self.periods_per_year

        portfolio_return = gross_return - financing_cost
        if portfolio_return <= -1.0:
            raise ValueError(f"Equity wiped out at cursor {cursor}: return {portfolio_return:.4f}")
        
        new_weights = prev_weights * (1 + asset_returns) / (1 + portfolio_return)
        self.weights[cursor] = new_weights
        self.returns[cursor] = portfolio_return
        self.financing[cursor] = financing_cost
        return np.array(new_weights)

    def _traded_notional(self, trades: np.ndarray) -> float:
        """Dollars traded per dollar of NAV, both sides, excluding the cash leg."""
        if self.cash_index is not None:
            trades = np.delete(trades, self.cash_index)
        return float(np.sum(np.abs(trades)))
    
    @property
    def returns_series(self) -> Optional[pd.Series]:
        """Portfolio returns indexed by date, or None if the portfolio is not initialized."""
        if self.returns is None:
            return None
        return pd.Series(self.returns, index=self.dates, dtype=float)

    @property
    def turnover_series(self) -> Optional[pd.Series]:
        """Portfolio turnover indexed by date, or None if the portfolio is not initialized."""
        if self.turnover is None:
            return None
        return pd.Series(self.turnover, index=self.dates, dtype=float)

    @property
    def trading_costs_series(self) -> Optional[pd.Series]:
        """Trading cost charged each period as a fraction of NAV, or None if not initialized."""
        if self.trading_costs is None:
            return None
        return pd.Series(self.trading_costs, index=self.dates, dtype=float)

    @property
    def taxes_series(self) -> Optional[pd.Series]:
        """Tax realized each period as a fraction of NAV (reported, not deducted from returns), or None if not initialized."""
        if self.taxes is None:
            return None
        return pd.Series(self.taxes, index=self.dates, dtype=float)

    @property
    def weights_frame(self) -> Optional[pd.DataFrame]:
        """Portfolio weights as a (dates x tickers) frame, or None if the portfolio is not initialized."""
        if self.weights is None:
            return None
        return pd.DataFrame(self.weights, index=self.dates, columns=self.tickers)

    @property
    def trades_frame(self) -> Optional[pd.DataFrame]:
        """Portfolio trades as a (dates x tickers) frame, or None if the portfolio is not initialized."""
        if self.trades is None:
            return None
        return pd.DataFrame.from_dict(self.trades, orient="index", columns=self.tickers).set_axis(self.dates[list(self.trades)])