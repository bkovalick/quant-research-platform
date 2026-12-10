import abc
import pandas as pd

class MarketDataGateway(abc.ABC):
    @abc.abstractmethod
    def get_price_data(self, tickers: list = None) -> pd.DataFrame:
        pass

    @abc.abstractmethod
    def get_sector_data(self, tickers: list) -> dict:
        pass

    @abc.abstractmethod
    def get_market_caps(self, tickers: list) -> dict:
        pass