import abc
import pandas as pd


class MarketDataGateway(abc.ABC):
    """A source of market data. Gateways are named after where the data comes from
    (yfinance, CSV, a broker feed...), not after the mode the system runs in: the mode
    is decided by which gateways get injected."""

    @abc.abstractmethod
    def get_price_data(self, tickers: list, start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
        """Close prices for exactly these tickers on [start_date, end_date): dates as index, tickers as columns."""

    @abc.abstractmethod
    def get_sector_data(self, tickers: list) -> dict:
        """Sector per ticker; None where unknown."""

    @abc.abstractmethod
    def get_market_caps(self, tickers: list) -> dict:
        """Market cap per ticker; 0 where unknown."""
