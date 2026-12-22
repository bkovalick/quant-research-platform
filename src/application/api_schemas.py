from pydantic import BaseModel
from typing import Dict, List, Any, Optional

class SeriesData(BaseModel):
    class Config:
        extra = "allow"

class SummaryData(BaseModel):
    class Config:
        extra = "allow"

class BacktestResultModel(BaseModel):
    summary: Dict[str, Any]
    series: Dict[str, Any]

class MonitoringStatsModel(BaseModel):
    ic_statistics: Dict[str, Any] | None = None
    ic_summary: Dict[str, Any] | None = None
    regression_summary: Dict[str, Any] | None = None

class StrategyRunModel(BaseModel):
    run_id: str
    strategy_name: str
    strategy_config: Dict[str, Any] | None = None
    metadata: Dict[str, Any] | None = None
    monitoring_stats: Optional[MonitoringStatsModel] = None
    result: BacktestResultModel

class ExperimentModel(BaseModel):
    experiment_id: str
    market_config: Dict[str, Any]
    strategy_runs: List[StrategyRunModel]

class ComputeSummaryRequest(BaseModel):
    """One run's series over a date window. Every list lines up with `dates`; null values are allowed
    (the UI sends NaN as null). The config blocks are the raw dicts from the experiment config."""
    dates: List[str]
    returns: List[Optional[float]]
    turnover: List[Optional[float]]
    benchmark_returns: List[Optional[float]]
    trading_costs: Optional[List[Optional[float]]] = None
    market_store_config: Dict[str, Any]
    market_state_config: Dict[str, Any]
    warmup_periods: int = 0
    # Index of the window's first row in the full run. When given, warmup_periods is ignored and the
    # warmup is the part of the full run's lookback_window that falls inside the window.
    window_offset: Optional[int] = None
