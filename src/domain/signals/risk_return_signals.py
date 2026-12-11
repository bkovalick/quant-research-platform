import numpy as np

from models.signals_config import SignalsConfig
from simulation.market_state import MarketState
from sklearn.covariance import LedoitWolf
from domain.signals.signals import Signals
from domain.signals.registry import register_signal

@register_signal("risk_return", "Risk / Return", config_keys=("black_litterman",), order=10)
class RiskReturnSignals(Signals):
    def __init__(self, 
                 market_state: MarketState, 
                 signals_config: SignalsConfig):
        super().__init__(market_state, signals_config)
        self._cov_cursor = None
        self._cov = None

    def mean_returns(self) -> np.ndarray:
        """ Annualized mean return """
        lookback_returns = self.lookback_returns()
        complete = lookback_returns.notna().all()
        mu = lookback_returns.mean() * self.ann_factor
        return mu.where(complete).to_numpy(dtype=float)

    def covariance_matrix(self) -> np.ndarray:
        """ Returns the annualized covariance matrix of asset returns. """
        if self._cov_cursor != self.market_state.cursor:
            self._cov_cursor = self.market_state.cursor
            self._cov = self._compute_covariance_matrix()
        return self._cov

    def _compute_covariance_matrix(self) -> np.ndarray:
        """ Ledoit-Wolf covariance over assets with a complete lookback window, embedded in the full universe matrix. """
        lookback_returns = self.lookback_returns()
        n = lookback_returns.shape[1]
        complete = lookback_returns.notna().all().to_numpy()
        cov = np.zeros((n, n))
        idx = np.flatnonzero(complete)

        if len(idx) >= 2 and len(lookback_returns) >= 2:
            lw = LedoitWolf(store_precision=False)
            lw.fit(lookback_returns.iloc[:, idx].to_numpy(dtype=float))
            cov[np.ix_(idx, idx)] = lw.covariance_ * self.ann_factor
        elif len(idx) == 1 and len(lookback_returns) >= 2:
            cov[idx[0], idx[0]] = lookback_returns.iloc[:, idx[0]].var() * self.ann_factor

        known_var = np.diag(cov)[idx]
        known_var = known_var[known_var > 0]
        fill_var = float(np.median(known_var)) if len(known_var) else 1e-4
        missing = np.flatnonzero(~complete)
        cov[missing, missing] = fill_var
        return 0.5 * (cov + cov.T)
    
    def portfolio_vol(self, curr_weights: np.ndarray) -> float:
        """ Computes the portfolio volatility given current weights. """
        cov = self.covariance_matrix()
        return np.sqrt(curr_weights.T @ cov @ curr_weights)

    @property
    def sector_dict(self) -> dict:
        """Returns {ticker: sector_name} for the investment universe."""
        result = {}
        for sector, members in self.market_state.sector_map.items():
            if isinstance(members, list):
                for _, ticker in members:
                    result[ticker] = sector
            else:
                _, ticker = members
                result[ticker] = sector
        return result