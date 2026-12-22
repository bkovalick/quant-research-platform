from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide as AlpacaOrderSide
from alpaca.trading.enums import TimeInForce as AlpacaTimeInForce
from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest

from trading_engine.trading_models import Order, Position, TradingPortfolio

# trading_client = TradingClient("YOUR_PAPER_KEY", "YOUR_PAPER_SECRET", paper=True)

# account = trading_client.get_account()
# print(f"Portfolio value: {account.portfolio_value}")

# order_data = MarketOrderRequest(
#     symbol="SPY",
#     qty=1,
#     side=OrderSide.BUY,
#     time_in_force=TimeInForce.DAY,
# )
# order = trading_client.submit_order(order_data=order_data)
# print(f"Submitted order ID: {order.id}")

class AlpacaTradingClient:
    def __init__(self, api_key: str, api_secret: str, paper: bool = True):
        self.paper = paper
        self._trading_client = TradingClient(api_key, api_secret, paper=paper)

    def get_account(self):
        return self._trading_client.get_account()

    def get_portfolio(self) -> TradingPortfolio:
        account = self._trading_client.get_account()
        positions = {
            position.symbol: Position(
                symbol=position.symbol,
                quantity=float(position.qty),
                average_cost=float(position.avg_entry_price),
                market_price=(None if position.current_price is None
                              else float(position.current_price)),
            )
            for position in self._trading_client.get_all_positions()
        }
        return TradingPortfolio(cash=float(account.cash), positions=positions)

    def submit_order(self, order: Order):
        """Submit a limit order if `order.price` is set, otherwise a market order."""
        params = {
            "symbol": order.symbol,
            "qty": order.quantity,
            "side": AlpacaOrderSide(order.side.value),
            "time_in_force": AlpacaTimeInForce(order.time_in_force.value),
        }
        if order.price is None:
            order_data = MarketOrderRequest(**params)
        else:
            order_data = LimitOrderRequest(**params, limit_price=order.price)
        return self._trading_client.submit_order(order_data=order_data)