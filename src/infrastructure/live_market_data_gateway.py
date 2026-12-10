import logging
import yfinance as yf
import pandas as pd

from models.market_config import MarketStoreConfig
from infrastructure.market_data_gateway import MarketDataGateway

logger = logging.getLogger(__name__)

SECTOR_MAX_AGE_DAYS = 180
MARKET_CAP_MAX_AGE_DAYS = 7

class LiveMarketDataGateway(MarketDataGateway):
    def __init__(self, market_store_config: MarketStoreConfig):
        """ Data gateway for fetching live market data using yfinance """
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
        
        return pd.DataFrame()

    def get_sector_data(self, tickers: list) -> dict:
        """Fetch sector data for the given tickers."""
        out = {}
        for ticker in tickers:
            try:
                out[ticker] = yf.Ticker(ticker).info.get("sector")
            except Exception as e:
                logger.warning("Could not fetch sector for %s: %s", ticker, e)
                out[ticker] = None
        return out

    def get_market_caps(self, tickers: list) -> dict:
        """Fetch market capitalization data for the given tickers."""
        out = {}
        for ticker in tickers:
            try:
                out[ticker] = yf.Ticker(ticker).info.get("marketCap")
            except Exception as e:
                logger.warning("Could not fetch market cap for %s: %s", ticker, e)
                out[ticker] = None
        return {ticker: value or 0 for ticker, value in out.items()}