import os
import logging
import yfinance as yf
import pandas as pd

from models.market_config import MarketStoreConfig
from infrastructure.market_data_cache import MarketDataCache, cache_enabled
from infrastructure.market_data_gateway import MarketDataGateway

logger = logging.getLogger(__name__)

SECTOR_MAX_AGE_DAYS = 180
MARKET_CAP_MAX_AGE_DAYS = 7

class BacktestMarketDataGateway(MarketDataGateway):
    def __init__(self, market_store_config: MarketStoreConfig):
        """ Data gateway for fetching market data using yfinance """
        self.market_store_config = market_store_config
        self.start_date = market_store_config.start_date
        self.end_date = market_store_config.end_date
        self.data_source = market_store_config.data_source
        self.tickers = market_store_config.tickers
        self.benchmark = market_store_config.benchmark

    def get_price_data(self, tickers: list = None) -> pd.DataFrame:
        """Fetch price data for the specified tickers, including the benchmark."""
        tickers = tickers if tickers is not None else self.tickers
        benchmark_ticker = self.benchmark
        if benchmark_ticker not in tickers:
            tickers.append(benchmark_ticker)
            
        logger.info("Fetching market data for %s tickers from source %s", len(tickers),
            list(self.data_source.keys()),)
        
        return self._get_price_data_by_source(
            tickers,
            self.start_date,
            self.end_date,
            list(self.data_source.keys())[0],
            list(self.data_source.values())[0]
        )

    def get_sector_data(self, tickers: list) -> dict:
        """Fetch sector data for the given tickers."""
        return self._get_info_field(tickers, "sector", SECTOR_MAX_AGE_DAYS)

    def get_market_caps(self, tickers: list) -> dict:
        """Fetch market capitalization data for the given tickers."""
        caps = self._get_info_field(tickers, "marketCap", MARKET_CAP_MAX_AGE_DAYS)
        return {ticker: value or 0 for ticker, value in caps.items()}

    def _get_price_data_by_source(self, 
                                  tickers: list, 
                                  start_date: pd.Timestamp, 
                                  end_date: pd.Timestamp, 
                                  source: str, 
                                  content: str) -> pd.DataFrame:
        """Fetch price data for the given tickers from the specified source."""
        logger.info("Fetching price data for %s tickers from source %s", len(tickers), source)
        if source == "yfinance":
            return self._get_price_data_y_finance(tickers, start_date, end_date)
        elif source == "csv":
            return self._get_price_data_csv(content)
        else:
            raise ValueError(f"Unknown source type: {source}")

    def _get_info_field(self, tickers: list, field: str, max_age_days: float) -> dict:
        """One yfinance ``Ticker.info`` field per ticker, via the on-disk cache unless it's turned off."""
        fetch_info = lambda ticker: yf.Ticker(ticker).info
        if cache_enabled():
            return MarketDataCache().get_info(tickers, field, fetch_info, max_age_days)
        out = {}
        for ticker in tickers:
            try:
                out[ticker] = fetch_info(ticker).get(field)
            except Exception as e:
                logger.warning("Could not fetch %s for %s: %s", field, ticker, e)
                out[ticker] = None
        return out

    def _get_price_data_y_finance(self, tickers: list, start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
        """Close prices, served from the on-disk cache; only missing tickers/dates are downloaded."""
        logger.info("Retrieving price data for %s tickers (%s to %s)", len(tickers), start_date, end_date)
        if not cache_enabled():
            return self._download_close(tickers, start_date, end_date)
        return MarketDataCache().get_close(tickers, start_date, end_date, self._download_close, self)

    def _get_price_data_csv(self, csv_file: str) -> pd.DataFrame:
        """Fetch price data from a CSV file."""
        logger.info("Loading price data from CSV %s", csv_file)
        if not os.path.exists(csv_file):
            raise FileNotFoundError(f"CSV file not found: {csv_file}")
        return pd.read_csv(csv_file, index_col=0, parse_dates=True)
    
    def _download_close(self, tickers: list, start_date: pd.Timestamp = None, end_date: pd.Timestamp = None) -> pd.DataFrame:
        """Download close price data from yfinance for the given tickers and date range."""
        logger.info("Downloading price data from yfinance for %s tickers (%s to %s)", len(tickers), start_date, end_date)
        data = yf.download(list(tickers), start=start_date, end=end_date, progress=False)
        logger.debug("Downloaded yfinance data with shape %s", getattr(data, "shape", None))
        return data.xs('Close', axis=1, level=0)