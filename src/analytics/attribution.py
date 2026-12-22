import pandas as pd
import numpy as np
from typing import Dict, Any, List

from models.backtest_run import BacktestRun

class PerformanceAttribution:

    def __init__(self, 
                 run: BacktestRun, 
                 annual_trading_days: int):
        self._run = run
        self._annual_trading_days = annual_trading_days

    def compute_attribution(self) -> Dict[str, Any]:
        """Compute performance attribution for the given backtest run."""
        return {
            "contributions": self._get_contributions(),
            "rolling_loadings": self._get_rolling_loadings()
        }

    def _get_rolling_loadings(self) -> List[Dict[str, Any]]:
        pass

    def _get_contributions(self) -> List[Dict[str, Any]]:
        pass