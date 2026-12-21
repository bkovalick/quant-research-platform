from dataclasses import dataclass, field
from typing import Dict, Any
from models.backtest_result import BacktestResult
from models.monitoring_stats import MonitoringStats

@dataclass(frozen=True)
class StrategyRun:
    run_id: str
    strategy_name: str
    result: BacktestResult
    monitoring_stats: MonitoringStats | None = None
    attribution: Dict[str, Any] | None = None
    strategy_config: Dict[str, Any] | None = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self, exclude_series=()) -> Dict[str, Any]:
        return {
            "run_id": self.run_id,
            "strategy_name": self.strategy_name,
            "strategy_config": self.strategy_config,
            "result": self.result.to_dict(exclude_series=exclude_series),
            "monitoring_stats": self.monitoring_stats.to_dict() if self.monitoring_stats is not None else None,
            "attribution": self.attribution,
            "metadata": self.metadata,
        }