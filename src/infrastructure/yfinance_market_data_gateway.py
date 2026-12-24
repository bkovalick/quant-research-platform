import logging
import threading
import yfinance as yf
import pandas as pd

from infrastructure.market_data_cache import MarketDataCache, cache_enabled
from infrastructure.market_data_gateway import MarketDataGateway

_YF_DOWNLOAD_LOCK = threading.Lock()

logger = logging.getLogger(__name__)

SECTOR_MAX_AGE_DAYS = 180
MARKET_CAP_MAX_AGE_DAYS = 7


def get_yfinance_info_field(tickers: list, field: str, max_age_days: float) -> dict:
    """One yfinance ``Ticker.info`` field per ticker, via the on-disk cache unless it's turned off.
    Module-level so that gateways whose prices come from elsewhere can still use it for metadata."""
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


def get_yfinance_sector_data(tickers: list) -> dict:
    return get_yfinance_info_field(tickers, "sector", SECTOR_MAX_AGE_DAYS)


def get_yfinance_market_caps(tickers: list) -> dict:
    caps = get_yfinance_info_field(tickers, "marketCap", MARKET_CAP_MAX_AGE_DAYS)
    return {ticker: value or 0 for ticker, value in caps.items()}


class YFinanceMarketDataGateway(MarketDataGateway):
    """Market data from yfinance, served from the on-disk cache when it's enabled."""

    def get_price_data(self, tickers: list, start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
        """Close prices; with the cache on, only missing tickers/dates are downloaded."""
        logger.info("Retrieving yfinance prices for %s tickers (%s to %s)", len(tickers), start_date, end_date)
        if not cache_enabled():
            return self._download_close(tickers, start_date, end_date)
        return MarketDataCache().get_close(tickers, start_date, end_date, self._download_close)

    def get_sector_data(self, tickers: list) -> dict:
        return get_yfinance_sector_data(tickers)

    def get_market_caps(self, tickers: list) -> dict:
        return get_yfinance_market_caps(tickers)

    @staticmethod
    def _download_close(tickers: list, start_date: pd.Timestamp, end_date: pd.Timestamp) -> pd.DataFrame:
        logger.info("Downloading price data from yfinance for %s tickers (%s to %s)", len(tickers), start_date, end_date)
        with _YF_DOWNLOAD_LOCK:  # yf.download keeps module-level state: two threads at once corrupt each other
            data = yf.download(list(tickers), start=start_date, end=end_date, progress=False)
        logger.debug("Downloaded yfinance data with shape %s", getattr(data, "shape", None))
        return data.xs('Close', axis=1, level=0)
