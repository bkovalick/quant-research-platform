"""Deploy, rebalance and submit through the web API, with a fake Alpaca and a fake replay.

These only use URLs, so they keep working when the code behind them moves.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from io import BytesIO
from types import SimpleNamespace

import pandas as pd
import pytest
from openpyxl import load_workbook

pytest.importorskip("httpx")   # fastapi's test client needs it
from alpaca.common.exceptions import APIError
from fastapi.testclient import TestClient

import application.trading.trading_service as service
import trading_engine.trading_client as trading_client
from application.controller import app
from infrastructure import alpaca_keys
from infrastructure.deployment_data_gateway import DeploymentDataGateway
from infrastructure.trading_data_gateway import TradingDataGateway
from test_strategy_broker import PRICES, FakeAlpacaApi
from trading_engine.trading_orchestrator import build_orders

TARGETS = {"one": {"AAPL": 0.5, "MSFT": 0.5}, "two": {"AAPL": 0.4, "XOM": 0.6}}


class FakeOrchestrator:
    """Stands in for the replay: fixed target weights, real order sizing."""

    def __init__(self, broker, strategy, **_):
        self.broker, self.last_target_weights = broker, pd.Series(TARGETS[strategy])

    def place_orders(self, rebalance_problem, dry_run=False):
        return build_orders(self.last_target_weights, self.latest_prices(), self.broker.get_portfolio())

    def latest_prices(self):
        return pd.Series(PRICES)


@pytest.fixture
def alpaca(monkeypatch, tmp_path):
    api = FakeAlpacaApi()
    monkeypatch.setenv("ALPACA_API_KEY", "key")
    monkeypatch.setenv("ALPACA_API_SECRET", "secret")
    monkeypatch.setattr(alpaca_keys, "KEYS_PATH", tmp_path / "alpaca_keys.json")
    monkeypatch.setattr(trading_client, "TradingClient", lambda *_, **__: api)
    monkeypatch.setattr(TradingDataGateway.__init__, "__defaults__", (tmp_path / "trading.db",))
    monkeypatch.setattr(DeploymentDataGateway.__init__, "__defaults__", (tmp_path / "deployed", tmp_path / "rebalances"))
    monkeypatch.setattr(service, "TradingOrchestrator", FakeOrchestrator)
    monkeypatch.setattr(service, "build_strategy_components", lambda strategy, _: SimpleNamespace(
        market_state=SimpleNamespace(current_date=lambda: pd.Timestamp(date.today())), strategy=strategy["name"],
        portfolio=None, signals_factory=None, tax_lot_ledger=None, rebalance_problem=None))
    return api


@pytest.fixture
def web(alpaca):
    return TestClient(app)


def _preview(web, response):
    """Wait for the preview job a deploy or rebalance started; returns its id and orders."""
    assert response.status_code == 200, response.text
    job_id = response.json()["job_id"]
    for _ in range(200):
        progress = web.get(f"/experiments/{job_id}").json()
        if progress["status"] in ("done", "failed"):
            break
        time.sleep(0.01)
    assert progress["status"] == "done", progress
    orders = web.get(f"/experiments/{job_id}/result").json()["orders"]
    return job_id, {(o["side"], o["symbol"]) for o in orders}


def _deploy(web, name):
    return _preview(web, web.post("/deployments", json={
        "market_store_config": {"start_date": "2020-01-01"}, "strategies": [{"name": name}]}))


def _rebalance(web, name):
    return _preview(web, web.post(f"/deployments/{name}/rebalance"))


def _submit(web, job_id):
    return web.post(f"/deployments/{job_id}/submit_orders")


def test_a_second_strategy_does_not_touch_the_first(web, alpaca):
    job, _ = _deploy(web, "one")
    assert _submit(web, job).status_code == 200
    alpaca.fill()
    job, orders = _deploy(web, "two")
    assert orders == {("buy", "AAPL"), ("buy", "XOM")}          # sells nothing of one's
    assert _submit(web, job).status_code == 200
    alpaca.fill()
    assert alpaca.shares == pytest.approx({"AAPL": 200 + 160, "MSFT": 100, "XOM": 545.4545})


def test_deploying_again_before_submitting(web, alpaca):
    _deploy(web, "one")
    job, _ = _deploy(web, "one")
    assert _submit(web, job).status_code == 200


def test_nothing_is_sent_or_recorded_while_orders_are_open(web, alpaca):
    job, _ = _deploy(web, "one")
    assert _submit(web, job).status_code == 200
    again, _ = _rebalance(web, "one")
    assert _submit(web, again).status_code == 409
    assert len(alpaca.orders) == 2
    assert len(DeploymentDataGateway().rebalances("one")) == 1


def test_a_preview_from_before_the_last_orders_filled_is_refused(web, alpaca):
    job, _ = _deploy(web, "one")
    assert _submit(web, job).status_code == 200                 # sent before the open: nothing filled yet
    stale, orders = _rebalance(web, "one")
    assert ("buy", "AAPL") in orders                            # so this preview wants to buy it all again
    alpaca.fill()
    response = _submit(web, stale)
    alpaca.fill()
    assert alpaca.shares == {"AAPL": 200, "MSFT": 100}
    assert response.status_code == 409


def test_two_submits_at_once_send_one_set_of_orders(web, alpaca, monkeypatch):
    first, _ = _deploy(web, "one")
    second, _ = _deploy(web, "one")
    send = alpaca.submit_order
    monkeypatch.setattr(alpaca, "submit_order", lambda order_data: (time.sleep(0.05), send(order_data))[1])
    with ThreadPoolExecutor() as pool:
        codes = sorted(r.status_code for r in pool.map(lambda job: _submit(web, job), (first, second)))
    assert codes == [200, 409] and len(alpaca.orders) == 2


def test_portfolio_of_the_account_and_of_one_strategy(web, alpaca):
    for name in ("one", "two"):
        job, _ = _deploy(web, name)
        assert _submit(web, job).status_code == 200
        alpaca.fill()

    account = web.get("/portfolio").json()
    assert {d["name"] for d in account["deployments"]} == {"one", "two"}
    assert {p["symbol"]: p["quantity"] for p in account["positions"]}["AAPL"] == 360
    assert {p["drift"] for p in account["positions"]} == {None}

    two = web.get("/portfolio", params={"deployment": "two"}).json()
    assert two["equity"] == pytest.approx(100_000)
    rows = {p["symbol"]: p for p in two["positions"]}
    assert rows.keys() == {"AAPL", "XOM"} and rows["AAPL"]["quantity"] == 160
    assert rows["AAPL"]["weight"] == pytest.approx(0.4) and rows["AAPL"]["drift"] == pytest.approx(0, abs=1e-6)


def test_pending_orders_are_listed_until_they_fill(web, alpaca):
    def pending(name):
        return web.get("/portfolio", params={"deployment": name}).json()["pending_orders"]

    for name in ("one", "two"):
        job, _ = _deploy(web, name)
        assert _submit(web, job).status_code == 200
    assert pending("one") == [
        {"symbol": "AAPL", "side": "buy", "quantity": 200, "filled_quantity": 0, "status": "accepted"},
        {"symbol": "MSFT", "side": "buy", "quantity": 100, "filled_quantity": 0, "status": "accepted"}]
    assert [o["symbol"] for o in pending("two")] == ["AAPL", "XOM"]
    assert web.get("/portfolio").json()["pending_orders"] == []
    alpaca.fill()
    assert pending("one") == []


@pytest.mark.parametrize("url", ["/portfolio", "/portfolio.xlsx"])
def test_portfolio_problems_are_explained(web, monkeypatch, url):
    assert web.get(url).status_code == 200
    unknown = web.get(url, params={"deployment": "three"})
    assert unknown.status_code == 404 and "No deployment named three" in unknown.text
    monkeypatch.delenv("ALPACA_API_KEY")
    no_keys = web.get(url)
    assert no_keys.status_code == 503 and "ALPACA_API_KEY" in no_keys.text


def test_a_new_user_connects_their_account_once(web, alpaca, monkeypatch):
    monkeypatch.delenv("ALPACA_API_KEY")
    monkeypatch.delenv("ALPACA_API_SECRET")
    config = {"market_store_config": {}, "strategies": [{"name": "one"}]}
    assert web.get("/portfolio").status_code == web.post("/deployments", json=config).status_code == 503

    def client(key, secret, **_):
        if (key, secret) != ("good", "keys"):
            alpaca_says_no = SimpleNamespace(get_account=lambda: (_ for _ in ()).throw(APIError("unauthorized")))
            return alpaca_says_no
        return alpaca
    monkeypatch.setattr(trading_client, "TradingClient", client)
    assert web.post("/alpaca-keys", json={"key": "good", "secret": "wrong"}).status_code == 400
    assert not alpaca_keys.KEYS_PATH.exists()                   # refused keys aren't saved

    connected = web.post("/alpaca-keys", json={"key": " good ", "secret": "keys\n"})
    assert connected.status_code == 200 and "keys" not in connected.text
    assert web.get("/portfolio").json()["deployments"] == []
    assert web.post("/alpaca-keys", json={"key": "good", "secret": "keys"}).status_code == 409


def test_excel_downloads(web, alpaca):
    job, _ = _deploy(web, "one")
    orders = load_workbook(BytesIO(web.get(f"/deployments/{job}/orders.xlsx").content))
    assert orders.sheetnames == ["Orders", "Summary"] and orders["Orders"].max_row == 3     # header, AAPL, MSFT
    _submit(web, job)
    alpaca.fill()
    positions = load_workbook(BytesIO(web.get("/portfolio.xlsx", params={"deployment": "one"}).content))
    assert positions.sheetnames == ["Positions", "Summary"] and positions["Positions"].max_row == 3
