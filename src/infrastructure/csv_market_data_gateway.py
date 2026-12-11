import os
import logging
import pandas as pd

from infrastructure.market_data_gateway import MarketDataGateway
from infrastructure.yfinance_market_data_gateway import get_yfinance_market_caps, get_yfinance_sector_data

logger = logging.getLogger(__name__)


class CsvMarketDataGateway(MarketDataGateway):
    """Prices from a CSV file (dates in the first column, one column per ticker).
    A price CSV carries no sector or market-cap data, so those still come from yfinance."""

    def __init__(self, csv_path: str):
        self.csv_path = csv_path

    def get_price_data(self, tickers: list, start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
        """The requested tickers the file has, on [start_date, end_date)."""
        logger.info("Loading price data from CSV %s", self.csv_path)
        if not os.path.exists(self.csv_path):
            raise FileNotFoundError(f"CSV file not found: {self.csv_path}")
        prices = pd.read_csv(self.csv_path, index_col=0, parse_dates=True).sort_index()

        missing = [t for t in tickers if t not in prices.columns]
        if missing:
            logger.warning("CSV %s has no prices for %s tickers: %s", self.csv_path, len(missing), missing[:10])
        prices = prices[[t for t in tickers if t in prices.columns]]

        if start_date is not None:
            prices = prices[prices.index >= pd.Timestamp(start_date)]
        if end_date is not None:
            prices = prices[prices.index < pd.Timestamp(end_date)]
        return prices

    def get_sector_data(self, tickers: list) -> dict:
        return get_yfinance_sector_data(tickers)

    def get_market_caps(self, tickers: list) -> dict:
        return get_yfinance_market_caps(tickers)
