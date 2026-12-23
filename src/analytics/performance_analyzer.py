from typing import Optional
from dataclasses import dataclass
import pandas as pd
import numpy as np

from domain.portfolio.portfolio import Portfolio
from models.backtest_result import BacktestResult
from models.market_config import MarketStoreConfig, MarketStateConfig

@dataclass(frozen=True)
class PreparedPerformanceInputs:
    portfolio_returns: pd.Series
    portfolio_turnover: pd.Series
    benchmark_returns: pd.Series
    trading_costs: pd.Series

class PerformanceAnalyzer:
    def compute_summary(self,
                        returns: pd.Series, 
                        turnover: pd.Series, 
                        benchmark_returns: pd.Series, 
                        risk_free_rate: float,
                        annual_trading_days: int,
                        warmup_periods: int = 0,
                        trading_costs: Optional[pd.Series] = None) -> dict:
        """Compute summary performance metrics for the portfolio.

        warmup_periods rows are dropped from every input first, so all metrics cover the
        same period. trading_costs defaults to zero when not given.
        """
        prepared = self._prepare_inputs(
            returns=returns,
            turnover=turnover,
            benchmark_returns=benchmark_returns,
            trading_costs=trading_costs,
            warmup_periods=warmup_periods,
        )

        return self._calculate_summary_performance(
            portfolio_returns=prepared.portfolio_returns,
            portfolio_turnover=prepared.portfolio_turnover,
            benchmark_returns=prepared.benchmark_returns,
            risk_free_rate=risk_free_rate,
            annual_trading_days=annual_trading_days,
            trading_costs=prepared.trading_costs,
        )   

    def compute(self,
                portfolio: Portfolio,
                market_store_config: MarketStoreConfig,
                market_state_config: MarketStateConfig,
                benchmark_returns: Optional[pd.Series]) -> BacktestResult:
        """Compute performance metrics for the portfolio and return a BacktestResult."""
        summary = self.compute_summary(
            returns=portfolio.returns_series,
            turnover=portfolio.turnover_series,
            benchmark_returns=benchmark_returns,
            risk_free_rate=market_store_config.risk_free_rate,
            annual_trading_days=market_state_config.annual_trading_days,
            warmup_periods=market_state_config.lookback_window,
            trading_costs=portfolio.trading_costs_series,
        )
        summary.update(self._tax_summary(portfolio, market_state_config))
        full_run = self._prepare_inputs(
            returns=portfolio.returns_series,
            turnover=portfolio.turnover_series,
            benchmark_returns=benchmark_returns,
            trading_costs=portfolio.trading_costs_series,
        )
        performance_series = self._calculate_performance_series(
            portfolio_weights=portfolio.weights_frame,
            portfolio_returns=full_run.portfolio_returns,
            portfolio_turnover=full_run.portfolio_turnover,
            benchmark_returns=full_run.benchmark_returns,
            risk_free_rate=market_store_config.risk_free_rate,
            annual_trading_days=market_state_config.annual_trading_days
        )
        return BacktestResult(
            summary=summary,
            series=performance_series
        )

    @staticmethod
    def _tax_summary(portfolio: Portfolio, market_state_config: MarketStateConfig) -> dict:
        """Realized tax per year (fraction of NAV) and the return after paying it, over the same
        post-warm-up period as the rest of the summary. Empty when the run kept no tax ledger."""
        taxes = portfolio.taxes_series
        if taxes is None or not taxes.any():
            return {}
        warmup = market_state_config.lookback_window
        returns, taxes = portfolio.returns_series.iloc[warmup:], taxes.iloc[warmup:]
        years = len(returns) / market_state_config.annual_trading_days
        after_tax_wealth = float(((1 + returns) * (1 - taxes)).prod())
        return {
            "realized_tax": float(taxes.sum()) / years,
            "after_tax_return": after_tax_wealth ** (1 / years) - 1,
        }

    def _prepare_inputs(self,
                        returns: pd.Series,
                        turnover: pd.Series,
                        benchmark_returns: Optional[pd.Series],
                        trading_costs: Optional[pd.Series] = None,
                        warmup_periods: int = 0) -> PreparedPerformanceInputs:
        """Align and trim inputs so summary and series computations share consistent data."""
        if warmup_periods < 0:
            raise ValueError("warmup_periods must be non-negative")

        aligned_benchmark = self._align_benchmark_returns(returns, benchmark_returns)
        trimmed_returns = returns.iloc[warmup_periods:] if warmup_periods > 0 else returns
        if trimmed_returns.empty:
            raise ValueError("No portfolio returns available after applying warmup_periods")

        trimmed_turnover = turnover.reindex(trimmed_returns.index).fillna(0.0)
        trimmed_benchmark = aligned_benchmark.reindex(trimmed_returns.index).fillna(0.0)
        trimmed_costs = (
            pd.Series(0.0, index=trimmed_returns.index)
            if trading_costs is None
            else trading_costs.reindex(trimmed_returns.index).fillna(0.0)
        )

        return PreparedPerformanceInputs(
            portfolio_returns=trimmed_returns,
            portfolio_turnover=trimmed_turnover,
            benchmark_returns=trimmed_benchmark,
            trading_costs=trimmed_costs,
        )

    def _calculate_performance_series(self,
                                      portfolio_weights: pd.DataFrame,
                                      portfolio_returns: pd.Series,
                                      portfolio_turnover: pd.Series,
                                      benchmark_returns: pd.Series,
                                      risk_free_rate: float,
                                      annual_trading_days: int) -> dict:
        """Calculate time-series performance metrics for the portfolio."""
        if annual_trading_days <= 0:
            raise ValueError("annual_trading_days must be greater than 0")

        wealth_factors = (1 + portfolio_returns).cumprod()
        cumulative_returns = wealth_factors - 1
        returns_std = portfolio_returns.std()
        standardized_returns = (
            (portfolio_returns - portfolio_returns.mean()) / returns_std
            if pd.notna(returns_std) and returns_std != 0
            else pd.Series(0.0, index=portfolio_returns.index)
        )

        drawdown_returns = cumulative_returns.iloc[annual_trading_days:] if annual_trading_days > 0 else cumulative_returns
        rolling_dd = self._calculate_rolling_drawdown(drawdown_returns, annual_trading_days)
        rolling_dd = align_series_to_dataframe(cumulative_returns.copy(), rolling_dd)
        return {
            "benchmark_wealth_factors": (1 + benchmark_returns).cumprod(),
            "portfolio_wealth_factors": wealth_factors,
            "benchmark_returns": benchmark_returns,
            "portfolio_weights": portfolio_weights,
            "portfolio_returns": portfolio_returns,
            "portfolio_turnover": portfolio_turnover,
            "cumulative_returns": cumulative_returns,
            "rolling_returns": self._calculate_rolling_returns(portfolio_returns, annual_trading_days),
            "rolling_volatility": self._calculate_rolling_volatility(portfolio_returns, annual_trading_days, annual_trading_days),
            "rolling_sharpe_ratio": self._calculate_rolling_sharpe_ratio(portfolio_returns, risk_free_rate, annual_trading_days, annual_trading_days),
            "rolling_alpha": self._calculate_rolling_alpha(portfolio_returns, benchmark_returns, risk_free_rate, annual_trading_days, annual_trading_days),
            "rolling_drawdown": rolling_dd,
            "rolling_turnover": self._calculate_rolling_turnover(portfolio_turnover, annual_trading_days, annual_trading_days),
            "monthly_returns": compound_by_period(portfolio_returns, "ME"),
            "yearly_returns": compound_by_period(portfolio_returns, "YE"),
            "benchmark_monthly_returns": compound_by_period(benchmark_returns, "ME"),
            "benchmark_yearly_returns": compound_by_period(benchmark_returns, "YE"),
            "standardized_returns": standardized_returns,
        }
    
    def _calculate_summary_performance(self,
                                       portfolio_returns: pd.Series,
                                       portfolio_turnover: pd.Series,
                                       benchmark_returns: pd.Series,
                                       risk_free_rate: float,
                                       annual_trading_days: int,
                                       trading_costs: pd.Series) -> dict:
        """Calculate summary-only performance metrics for the portfolio."""
        if annual_trading_days <= 0:
            raise ValueError("annual_trading_days must be greater than 0")
        if portfolio_returns is None or portfolio_returns.empty:
            raise ValueError("portfolio_returns must be non-empty")

        wealth_factors = (1 + portfolio_returns).cumprod()
        cumulative_returns = wealth_factors - 1
        num_periods = cumulative_returns.shape[0]
        years = num_periods / annual_trading_days
        annualized_return = wealth_factors.iloc[-1] ** (1 / years) - 1
        arithmetic_annualized_return = portfolio_returns.mean() * annual_trading_days
        annualized_volatility = portfolio_returns.std() * np.sqrt(annual_trading_days)
        sharpe_ratio = (
            (arithmetic_annualized_return - risk_free_rate) / annualized_volatility
            if annualized_volatility != 0 else 0.0
        )
        max_drawdown = abs(self._calculate_max_drawdown(cumulative_returns))
        max_drawdown_duration = self._calculate_max_drawdown_days(cumulative_returns)
        avg_drawdown = abs(self._calculate_avg_drawdown(cumulative_returns))
        tracking_error = self._calculate_tracking_error(portfolio_returns, benchmark_returns, annual_trading_days)
        information_ratio = self._calculate_information_ratio(annualized_return, portfolio_returns, benchmark_returns, annual_trading_days)
        summary = {
            "return": annualized_return,
            "volatility": annualized_volatility,
            "sharpe_ratio": sharpe_ratio,
            "sortino_ratio": self._calculate_sortino_ratio(arithmetic_annualized_return, portfolio_returns, risk_free_rate, annual_trading_days),
            "max_drawdown": max_drawdown,
            "max_drawdown_duration": max_drawdown_duration,
            "avg_drawdown": avg_drawdown,   
            "turnover": portfolio_turnover.mean() * annual_trading_days,
            "trading_cost": trading_costs.mean() * annual_trading_days,
            "excess_return": self._calculate_excess_return(portfolio_returns, annual_trading_days, benchmark_returns),
            "calmar_ratio": annualized_return / max_drawdown if max_drawdown != 0 else 0.0,
            "tracking_error": tracking_error,
            "information_ratio": information_ratio,
            "win_rate": (portfolio_returns > 0).mean(),
            "loss_rate": (portfolio_returns < 0).mean(),
            "average_win": portfolio_returns[portfolio_returns > 0].mean() if (portfolio_returns > 0).any() else 0.0,
            "average_loss": portfolio_returns[portfolio_returns < 0].mean() if (portfolio_returns < 0).any() else 0.0,
            "skewness": portfolio_returns.skew(),
            "kurtosis": portfolio_returns.kurt(),
            "var_95": portfolio_returns.quantile(0.05),
            "var_97.5": portfolio_returns.quantile(0.025),
            "var_99": portfolio_returns.quantile(0.01),
        }
        var_95  = summary["var_95"]
        var_975 = summary["var_97.5"]
        var_99  = summary["var_99"]
        summary.update({
            "cvar_95":   portfolio_returns[portfolio_returns < var_95 ].mean() if (portfolio_returns < var_95 ).any() else 0.0,
            "cvar_97.5": portfolio_returns[portfolio_returns < var_975].mean() if (portfolio_returns < var_975).any() else 0.0,
            "cvar_99":   portfolio_returns[portfolio_returns < var_99 ].mean() if (portfolio_returns < var_99 ).any() else 0.0,
            "excess_return_decay": self._calculate_excess_return(
                portfolio_returns.iloc[-annual_trading_days:],
                annual_trading_days,
                benchmark_returns.iloc[-annual_trading_days:]
            ) if len(portfolio_returns) >= annual_trading_days else None,
        })
        return summary
    
    def _calculate_sortino_ratio(self, 
                                 annualized_return: float, 
                                 portfolio_returns: pd.Series, 
                                 risk_free_rate: float,
                                 annual_trading_days: int) -> float:
        """ Calculate Annualised Sortino ratio: excess return over rf divided by downside deviation. """
        downside_std = portfolio_returns[portfolio_returns < 0].std()
        if not pd.notna(downside_std) or downside_std == 0:
            return 0.0
        return (annualized_return - risk_free_rate) / (downside_std * np.sqrt(annual_trading_days))
    
    def _calculate_max_drawdown(self, 
                                cumulative_returns: pd.Series) -> float:
        """Calculate maximum drawdown from cumulative returns."""
        wealth = 1 + cumulative_returns
        running_max = wealth.cummax()
        drawdown = (wealth - running_max) / running_max
        return float(drawdown.min())

    def _calculate_max_drawdown_days(self, 
                                     cumulative_returns: pd.Series) -> int:
        """Calculate the longest drawdown duration in periods (peak to recovery or end)."""
        running_max = cumulative_returns.cummax()
        is_underwater = (cumulative_returns < running_max).astype(int)
        not_underwater_cumsum = (1 - is_underwater).cumsum()
        max_streak = is_underwater.groupby(not_underwater_cumsum).sum().max()
        return int(max_streak) if not pd.isna(max_streak) else 0

    def _calculate_avg_drawdown(self, 
                                cumulative_returns: pd.Series) -> float:
        """Mean of all individual drawdown values at each point in time."""
        wealth = 1 + cumulative_returns
        running_max = wealth.cummax()
        drawdown = (wealth - running_max) / running_max
        negative_drawdowns = drawdown[drawdown < 0]
        if negative_drawdowns.empty:
            return 0.0
        result = float(negative_drawdowns.mean())
        return result if np.isfinite(result) else 0.0

    def _calculate_rolling_drawdown(self, 
                                    cumulative: pd.Series, 
                                    window: int) -> pd.Series:
        """Calculate rolling drawdown series over a specified window."""
        return cumulative.rolling(window, min_periods=1).apply(self._calculate_max_drawdown, raw=False)

    def _calculate_rolling_returns(self, 
                                   returns: pd.Series, 
                                   window: int) -> pd.Series:
        """Calculate rolling return over a specified window."""
        rolling_return = (1 + returns).rolling(window=window).apply(np.prod, raw=True) - 1
        return rolling_return

    def _calculate_rolling_volatility(self, 
                                      returns: pd.Series,
                                      window: int,
                                      annual_trading_days: int) -> pd.Series:
        """Calculate annualised rolling volatility over a specified window."""
        return returns.rolling(window=window).std() * np.sqrt(annual_trading_days)

    def _calculate_rolling_sharpe_ratio(self,
                                        returns: pd.Series,
                                        risk_free_rate: float,
                                        window: int,
                                        annual_trading_days: int) -> pd.Series:
        """Calculate rolling Sharpe ratio over a specified window, annualised by annual_trading_days."""
        rf_per_period = risk_free_rate / annual_trading_days
        rolling_mean = returns.rolling(window=window).mean()
        rolling_std = returns.rolling(window=window).std()
        sharpe = ((rolling_mean - rf_per_period) / rolling_std) * np.sqrt(annual_trading_days)
        return sharpe.replace([np.inf, -np.inf], np.nan)

    def _calculate_rolling_alpha(self,
                                 portfolio_returns: pd.Series,
                                 benchmark_returns: pd.Series,
                                 risk_free_rate: float,
                                 window: int,
                                 annual_trading_days: int) -> pd.Series:
        """Calculate annualized rolling Jensen's alpha from portfolio and benchmark returns."""
        rf_per_period = risk_free_rate / annual_trading_days
        portfolio_excess = portfolio_returns - rf_per_period
        benchmark_excess = benchmark_returns - rf_per_period
        rolling_covariance = portfolio_excess.rolling(window=window).cov(benchmark_excess)
        rolling_benchmark_variance = benchmark_excess.rolling(window=window).var()
        rolling_beta = rolling_covariance / rolling_benchmark_variance
        rolling_alpha = (
            portfolio_excess.rolling(window=window).mean()
            - rolling_beta * benchmark_excess.rolling(window=window).mean()
        ) * annual_trading_days
        return rolling_alpha.replace([np.inf, -np.inf], np.nan)

    def _calculate_rolling_turnover(self,
                                    turnover: pd.Series,
                                    window: int,
                                    annual_trading_days: int) -> pd.Series:
        """Calculate rolling annualised turnover over a specified window."""
        return turnover.rolling(window=window).mean() * annual_trading_days

    def _calculate_tracking_error(self, 
                                  portfolio_returns: pd.Series, 
                                  benchmark_returns: pd.Series, 
                                  annual_trading_days: int) -> float:
        """Calculate tracking error as the annualised standard deviation of excess returns."""
        tracking_error = (portfolio_returns - benchmark_returns).std() * np.sqrt(annual_trading_days)
        return float(tracking_error) if np.isfinite(tracking_error) else 0.0

    def _calculate_information_ratio(self, 
                                     annualized_return: float, 
                                     portfolio_returns: pd.Series, 
                                     benchmark_returns: pd.Series,
                                     annual_trading_days: int) -> float:
        """Calculate Information Ratio: annualised active return divided by tracking error."""
        if benchmark_returns is None or len(benchmark_returns) == 0:
            return 0.0
        benchmark_annualized = (1 + benchmark_returns).prod() ** (annual_trading_days / len(benchmark_returns)) - 1
        active_return = annualized_return - benchmark_annualized
        tracking_error = self._calculate_tracking_error(portfolio_returns, benchmark_returns, annual_trading_days)
        if not np.isfinite(tracking_error) or tracking_error == 0:
            return 0.0
        return active_return / tracking_error        

    def _calculate_excess_return(self, 
                                 portfolio_returns: pd.Series,
                                 annualization_factor: int, 
                                 benchmark_returns: pd.Series) -> float:
        """Calculate excess return of the portfolio against a benchmark."""
        aligned = pd.concat([portfolio_returns, benchmark_returns], axis=1, join='inner')
        aligned.columns = ['portfolio', 'benchmark']

        if aligned.empty or len(aligned) < 2:
            return 0.0
        
        portfolio_annualized = (1 + aligned['portfolio']).prod() ** (annualization_factor / len(aligned)) - 1
        benchmark_annualized = (1 + aligned['benchmark']).prod() ** (annualization_factor / len(aligned)) - 1
        return portfolio_annualized - benchmark_annualized

    def _align_benchmark_returns(self, 
                                 portfolio_returns: pd.Series,
                                 benchmark_returns: Optional[pd.Series]) -> pd.Series:
        """Aligns benchmark returns to the portfolio returns index, filling missing values with 0."""
        if portfolio_returns is None or len(portfolio_returns) == 0:
            raise ValueError("Portfolio Returns must exist in order to reindex Benchmark")
        if benchmark_returns is None:
            raise ValueError("Benchmark returns must exist in order to analyze performance")
        return benchmark_returns.reindex(portfolio_returns.index).fillna(0)
    

def align_series_to_dataframe(df: pd.DataFrame, series: pd.Series) -> pd.Series:
    """Aligns a Series to a DataFrame's index, prepending NaNs for any missing initial periods."""
    n = len(df) - len(series)
    nan_part = pd.Series([np.nan] * n, index=df.index[:n])
    aligned = pd.concat([nan_part, series])
    aligned = aligned.reindex(df.index)
    return aligned

def compound_by_period(returns: pd.Series | None, rule: str) -> pd.Series:
    """Compound periodic returns into calendar periods (e.g., month-end, year-end)."""
    if returns is None or len(returns) == 0:
        return pd.Series(dtype=float)
    r = pd.Series(returns, dtype=float).replace([np.inf, -np.inf], np.nan).dropna()
    r.index = pd.to_datetime(r.index)
    return ((1.0 + r).resample(rule).prod(min_count=1) - 1.0).dropna()