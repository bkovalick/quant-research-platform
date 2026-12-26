import numpy as np
import pandas as pd
import uuid
import logging
import multiprocessing 
import json
import threading
from dataclasses import dataclass
from datetime import datetime
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from typing import Optional

from application.progress import ProgressCallback, QueueReporter, RunCancelled, raise_if_cancelled
from domain.portfolio.portfolio import Portfolio
from domain.portfolio.tax_lot_ledger import TaxLotLedger
from analytics.performance_analyzer import PerformanceAnalyzer
from analytics.diagnostics import FactorRegressionDiagnostics, LongOnlyICDiagnostics, PairsSpreadDiagnostics
from analytics.attribution import PerformanceAttribution
from simulation.backtesting_engine import BacktestingEngine
from domain.market_state import MarketState
from services.strategy_factory import StrategyFactory
from services.optimizer_factory import OptimizerFactory
from services.signals_factory import SignalFactory, check_signal_settings
from models.strategy_run import StrategyRun
from models.market_config import MarketStoreConfig, MarketStateConfig
from models.rebalance_config import RebalanceProblemConfig
from models.rebalance_problem import RebalanceProblem
from models.signals_config import SignalsConfig
from models.experiment import Experiment
from models.backtest_result import BacktestResult
from models.monitoring_stats import MonitoringStats
from models.backtest_run import BacktestRun
from infrastructure.yfinance_market_data_gateway import YFinanceMarketDataGateway
from infrastructure.csv_market_data_gateway import CsvMarketDataGateway
from infrastructure.market_data_gateway import MarketDataGateway
from infrastructure.fundamental_data_gateway import FundamentalDataGateway
from infrastructure.market_data_store import MarketDataStore

logger = logging.getLogger(__name__)

_MARKET_STORE_CACHE = {}
_DRAIN_STOP = ("__stop__", {})
_CANCEL_POLL_S = 0.5

def _drain_progress(queue, progress: ProgressCallback) -> None:
    """Forward progress events from worker processes to the in-process callback."""
    while True:
        try:
            item = queue.get()
        except (EOFError, OSError):
            return
        if item == _DRAIN_STOP:
            return
        name, fields = item
        progress(name, **fields)

def _market_store_cache_key(market_store_config: MarketStoreConfig) -> str:
    """Build a stable, hashable cache key from config contents."""
    return json.dumps(market_store_config.to_dict(), sort_keys=True, default=str)

def get_market_store(market_store_config: MarketStoreConfig) -> MarketDataStore:
    """Cache market data store per process and config to avoid repeated loads."""
    cache_key = _market_store_cache_key(market_store_config)
    if cache_key not in _MARKET_STORE_CACHE:
        _MARKET_STORE_CACHE[cache_key] = MarketDataStore(
            market_store_config,
            build_market_data_gateway(market_store_config),
            build_fundamental_data_gateway()
        )
    return _MARKET_STORE_CACHE[cache_key]

def build_market_data_gateway(market_store_config: MarketStoreConfig) -> MarketDataGateway:
    """Build the gateway for the configured price source: data_source is {source_name: content}."""
    data_source = market_store_config.data_source or {}
    if len(data_source) != 1:
        raise ValueError(f"Configure exactly one market data source, got: {list(data_source)}")
    (source, content), = data_source.items()
    if source == "yfinance":
        return YFinanceMarketDataGateway()
    if source == "csv":
        return CsvMarketDataGateway(content)
    raise ValueError(f"Unknown market data source: {source}")

def build_fundamental_data_gateway() -> FundamentalDataGateway:
    """Build and return a FundamentalDataGateway instance."""
    return FundamentalDataGateway()

def build_monitors(run: BacktestRun, monitoring_type, periods_per_year: Optional[int] = None) -> list:
    """Build a list of monitoring objects based on the run and monitoring type."""
    monitors = []

    strategy_monitor = {
        "long_only": LongOnlyICDiagnostics,
        "pairs": PairsSpreadDiagnostics,
    }.get(monitoring_type)

    if strategy_monitor is not None:
        monitors.append(strategy_monitor(run))

    monitors.append(FactorRegressionDiagnostics(run, periods_per_year=periods_per_year))

    return monitors

def build_performance_attribution(run: BacktestRun, annual_trading_days: int) -> PerformanceAttribution:
    """Build a PerformanceAttribution object for the given backtest run."""
    return PerformanceAttribution(run, annual_trading_days)

def merge_monitoring_stats(*stats: Optional[MonitoringStats]) -> MonitoringStats:
    """Merge multiple MonitoringStats objects into a single one, preferring non-None values."""
    merged = {
        "ic_statistics": None,
        "ic_summary": None,
        "regression_summary": None,
    }

    for stat in stats:
        if stat is None:
            continue
        if stat.ic_statistics is not None:
            merged["ic_statistics"] = stat.ic_statistics
        if stat.ic_summary is not None:
            merged["ic_summary"] = stat.ic_summary
        if stat.regression_summary is not None:
            merged["regression_summary"] = stat.regression_summary

    return MonitoringStats(
        ic_statistics=merged["ic_statistics"],
        ic_summary=merged["ic_summary"],
        regression_summary=merged["regression_summary"],
    )
    
def build_signal_config(strategy_cfg: dict) -> Optional[SignalsConfig]:
    """Build a SignalsConfig from the strategy configuration, or return None if not specified."""
    cfg = strategy_cfg.get("signals_config")
    if not cfg: 
        return None
    return SignalsConfig.from_dict(cfg, strategy_cfg.get("market_state_config", {}).get("market_frequency", "d"))

def build_market_state_config(strategy_cfg: dict) -> MarketStateConfig:
    """Build a MarketStateConfig from the strategy configuration."""
    cfg = strategy_cfg.get("market_state_config")
    if not cfg: raise ValueError("Error: Market state configuration must be present to run a backtest")
    return MarketStateConfig.from_dict(cfg)

def build_signals_factory(strategy_cfg: dict, market_state: MarketState) -> SignalFactory:
    """Build a SignalFactory based on the strategy configuration and market state."""
    signal_config = build_signal_config(strategy_cfg)
    signals_factory = SignalFactory(signal_config, market_state)
    return signals_factory

def build_tax_lot_ledger(rebalance_problem) -> Optional[TaxLotLedger]:
    """Every run gets a ledger, so realized taxes are reported whether or not the optimizer minimizes them."""
    return TaxLotLedger()

def run_strategy_worker(strategy_cfg: dict,
                        market_store_config: MarketStoreConfig,
                        progress: Optional[ProgressCallback] = None,
                        cancel_event=None) -> Optional[StrategyRun]:
    """cancel_event (a threading.Event, or a Manager Event in worker processes) stops the
    strategy at its next progress report by raising RunCancelled, which is re-raised."""
    name = strategy_cfg.get("name", "Unnamed Strategy")

    def report(**fields):
        raise_if_cancelled(cancel_event, fields.get("phase"))
        if progress is not None:
            progress(name, **fields)

    try:
        run = _run_strategy(strategy_cfg, market_store_config, report)
    except RunCancelled:
        logger.info("Strategy %s stopped", name)
        report(phase="cancelled")
        raise
    except Exception as exc:
        logger.exception("Strategy %s failed", name)
        report(phase="failed", error=f"{type(exc).__name__}: {exc}")
        return None
    report(phase="done")
    return run

@dataclass
class StrategyComponents:
    """Everything needed to step one strategy through the market: shared by backtests and trading."""
    market_state: MarketState
    market_state_config: MarketStateConfig
    rebalance_problem: RebalanceProblem
    strategy: object
    signals_factory: SignalFactory
    portfolio: Portfolio
    tax_lot_ledger: Optional[TaxLotLedger]


def build_strategy_components(strategy_cfg: dict, market_store_config: MarketStoreConfig) -> StrategyComponents:
    """Load the market data and build the strategy, its signals, portfolio and tax ledger from config."""
    market_store = get_market_store(market_store_config)
    market_state_config = build_market_state_config(strategy_cfg)
    market_state = MarketState(market_store, market_state_config)

    rebalance_problem = RebalanceProblem.from_config(
        RebalanceProblemConfig.from_dict(strategy_cfg["rebalance_problem"]), market_state,
        market_store_config, market_state_config
    )
    optimizer = OptimizerFactory.create_optimizer(rebalance_problem.optimizer_type, rebalance_problem)
    portfolio = Portfolio(
        financing_rate=market_store_config.risk_free_rate + rebalance_problem.financing_spread,
        periods_per_year=market_state_config.annual_trading_days,
        transaction_cost=market_store_config.transaction_cost,
        cash_index=rebalance_problem.cash_index,
    )
    return StrategyComponents(
        market_state=market_state,
        market_state_config=market_state_config,
        rebalance_problem=rebalance_problem,
        strategy=StrategyFactory.create_strategy(rebalance_problem, optimizer),
        signals_factory=build_signals_factory(strategy_cfg, market_state),
        portfolio=portfolio,
        tax_lot_ledger=build_tax_lot_ledger(rebalance_problem),
    )


def _run_strategy(strategy_cfg: dict, market_store_config: MarketStoreConfig, report) -> StrategyRun:
    logger.info(f"Running strategy: {strategy_cfg.get('name', 'Unnamed Strategy')}")
    print(f"Running strategy: {strategy_cfg.get('name', 'Unnamed Strategy')}")
    check_signal_settings(strategy_cfg)
    report(phase="loading_data")
    c = build_strategy_components(strategy_cfg, market_store_config)
    market_state, market_state_config, rebalance_problem = c.market_state, c.market_state_config, c.rebalance_problem

    run = BacktestingEngine(
        c.portfolio,
        c.strategy,
        market_state,
        c.signals_factory,
        c.tax_lot_ledger,
        progress_callback=lambda pct, as_of: report(
            phase="running", pct=pct, as_of=as_of.strftime("%Y-%m-%d")
        ),
    ).run_backtest(rebalance_problem)

    report(phase="analyzing", pct=100.0)

    portfolio_results = PerformanceAnalyzer().compute(
        run.portfolio,
        market_store_config,
        market_state_config,
        market_state.market_returns,
    )

    # Diagnostics are extras: one failing (e.g. the factor data download) must not lose the backtest.
    stats = []
    for monitor in build_monitors(run, rebalance_problem.monitoring_type,
                                  market_state_config.annual_trading_days):
        try:
            stats.append(monitor.analyze())
        except Exception:
            logger.exception("%s failed for strategy %s; its diagnostics are left out",
                             type(monitor).__name__, strategy_cfg["name"])

    monitoring_stats = merge_monitoring_stats(*stats)

    performance_attribution = None
    try:
        performance_attribution = build_performance_attribution(run, market_state_config.annual_trading_days).compute_attribution()
    except Exception:
        logger.exception("Performance attribution failed for strategy %s; its diagnostics are left out", strategy_cfg["name"])
    
    return StrategyRun(
        run_id=str(uuid.uuid4()),
        strategy_name=strategy_cfg["name"],
        result=portfolio_results,
        monitoring_stats=monitoring_stats,
        attribution=performance_attribution,
        strategy_config=strategy_cfg,
        metadata={"timestamp": datetime.now(), "username": "bkovalick", "engine_version": "1.0.0"},
    )

class ExperimentRunner:
    def __init__(self, config: dict, max_workers: Optional[int] = None):
        self.config = config
        self.max_workers = max_workers or 2
        logger.info("ExperimentRunner initialized with %s strategies", len(self.config.get("strategies", [])))
        print(f"ExperimentRunner initialized with {len(self.config.get('strategies', []))} strategies")

    def run(self, progress: Optional[ProgressCallback] = None, cancel_event=None) -> Experiment:
        """Run the experiment sequentially. Raises RunCancelled once cancel_event is set."""
        m_cfg = self._get_market_config()
        experiment = self._create_experiment(m_cfg)
        logger.info("Starting sequential experiment run")
        for strategy_cfg in self.config["strategies"]:
            run = run_strategy_worker(strategy_cfg, m_cfg, progress, cancel_event)
            if run is not None:
                experiment.add_run(run)
        if experiment.strategy_runs:
            experiment.add_run(self._build_benchmark_run(m_cfg, experiment))
        logger.info("Sequential experiment run complete with %s strategy runs", len(experiment.strategy_runs))
        print("Sequential experiment run complete with %s strategy runs" % len(experiment.strategy_runs))
        return experiment

    def run_parallel(self, progress: Optional[ProgressCallback] = None, max_workers: Optional[int] = None,
                     cancel_event: Optional[threading.Event] = None) -> Experiment:
        """Run the experiment in parallel using the specified number of workers."""
        max_workers = max_workers or self.max_workers
        m_cfg = self._get_market_config()
        experiment = self._create_experiment(m_cfg)
        strategies = self.config["strategies"]

        logger.info(f"Running {len(strategies)} strategies in parallel with max_workers={max_workers}")
        get_market_store(m_cfg)
        needs_manager = progress is not None or cancel_event is not None
        manager = multiprocessing.Manager() if needs_manager else None
        drainer = None
        try:
            worker_progress = None
            worker_cancel = None
            if manager is not None:
                worker_cancel = manager.Event()
            if progress is not None:
                queue = manager.Queue()
                worker_progress = QueueReporter(queue)
                drainer = threading.Thread(target=_drain_progress, args=(queue, progress), daemon=True)
                drainer.start()
            with ProcessPoolExecutor(max_workers=max_workers) as executor:
                pending = {
                    executor.submit(run_strategy_worker, s_cfg, m_cfg, worker_progress, worker_cancel)
                    for s_cfg in strategies
                }
                cancelled = False
                while pending:
                    done, pending = wait(pending, timeout=_CANCEL_POLL_S, return_when=FIRST_COMPLETED)
                    if not cancelled and cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        worker_cancel.set()
                        for future in pending:
                            future.cancel()  # only succeeds for strategies not started yet
                    if cancelled:
                        continue  # running strategies exit with RunCancelled; nothing to keep
                    for future in done:
                        run = future.result()
                        if run is not None:
                            experiment.add_run(run)
                if cancelled:
                    raise RunCancelled("Run stopped")
        finally:
            if drainer is not None:
                queue.put(_DRAIN_STOP)
                drainer.join(timeout=5)
            if manager is not None:
                manager.shutdown()
        if experiment.strategy_runs:
            experiment.add_run(self._build_benchmark_run(m_cfg, experiment))
        logger.info("Parallel experiment run complete with %s strategy runs", len(experiment.strategy_runs))
        print("Parallel experiment run complete with %s strategy runs" % len(experiment.strategy_runs))
        return experiment

    def _get_market_config(self) -> MarketStoreConfig:
        """Retrieve the market store configuration from the experiment configuration."""
        cfg = self.config.get("market_store_config")
        if not cfg: raise ValueError("Error: Market store configuration must be present")
        return MarketStoreConfig.from_dict(cfg)

    def _create_experiment(self, m_cfg: MarketStoreConfig) -> Experiment:
        """Create a new experiment instance with a unique ID and the given market configuration."""
        return Experiment(experiment_id=str(uuid.uuid4()), created_at=datetime.now(), market_config=m_cfg)        

    def _build_benchmark_run(self, m_cfg: MarketStoreConfig, experiment: Experiment) -> StrategyRun:
        """Build a benchmark strategy run based on the first strategy run in the experiment."""
        first = experiment.strategy_runs[0]
        state_cfg = build_market_state_config(self.config["strategies"][0])
        dates = first.result.series["portfolio_returns"].index

        store = get_market_store(m_cfg)
        market_state = MarketState(store, state_cfg)
        if market_state.market_returns is None:
            raise ValueError("Benchmark returns are required to build the benchmark run")
        bench_returns = market_state.market_returns.reindex(dates).fillna(0)

        result = self._benchmark_result(m_cfg, state_cfg, bench_returns, dates)
        return StrategyRun(
            run_id=str(uuid.uuid4()),
            strategy_name=m_cfg.benchmark,
            result=result,
            monitoring_stats=None,
            strategy_config=None,
            metadata={"timestamp": datetime.now(), "username": "bkovalick", "engine_version": "1.0.0"},
        )
    
    def _benchmark_result(self, 
                          market_store_config: MarketStoreConfig,
                          market_state_config: MarketStateConfig, 
                          benchmark_returns: pd.Series,
                          dates: pd.DatetimeIndex) -> BacktestResult:
        """Compute benchmark results for comparison."""
        benchmark_name = market_store_config.benchmark
        portfolio = Portfolio()
        portfolio.initialize(dates, np.array([benchmark_name]), np.array([1.0]))
        portfolio.returns = benchmark_returns.reindex(dates).fillna(0.0).to_numpy(dtype=float)
        portfolio.weights[:] = 1.0
        analyzer = PerformanceAnalyzer()
        return analyzer.compute(
            portfolio, market_store_config, market_state_config, benchmark_returns
        )