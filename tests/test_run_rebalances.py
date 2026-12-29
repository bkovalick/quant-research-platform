"""The scheduled rebalance script, with the fake Alpaca and fake replay from the API tests."""
from datetime import date

import pytest

pytest.importorskip("httpx")
import run_rebalances as script
from infrastructure.deployment_data_gateway import DeploymentDataGateway
from test_deployments_api import TARGETS, _deploy, _submit, alpaca, web  # noqa: F401  (fixtures)


@pytest.fixture
def two_strategies(web, alpaca):  # noqa: F811
    for name in ("one", "two"):
        job, _ = _deploy(web, name)
        assert _submit(web, job).status_code == 200
        alpaca.fill()
    return alpaca


def _make_due(monkeypatch, name, new_targets):
    gateway = DeploymentDataGateway()
    deployment = gateway.get(name)
    deployment.next_rebalance = date.today()
    gateway._write(deployment)
    monkeypatch.setitem(TARGETS, name, new_targets)


def test_only_a_due_strategy_trades_and_only_with_send(two_strategies, monkeypatch):
    before = len(two_strategies.orders)
    assert script.run_rebalances(send=True)
    assert len(two_strategies.orders) == before            # nothing is due

    _make_due(monkeypatch, "one", {"AAPL": 0.9, "MSFT": 0.1})
    assert script.run_rebalances(send=False)
    assert len(two_strategies.orders) == before
    assert DeploymentDataGateway().get("one").is_due(date.today())   # still to be done

    assert script.run_rebalances(send=True)
    assert len(two_strategies.orders) == before + 2
    assert DeploymentDataGateway().rebalances("one")[-1].reason == "scheduled"

    assert script.run_rebalances(send=True)
    assert len(two_strategies.orders) == before + 2        # a second run that day sends nothing


def test_one_strategy_failing_does_not_stop_the_next(two_strategies, monkeypatch):
    _make_due(monkeypatch, "one", {"AAPL": 0.9, "MSFT": 0.1})
    assert script.run_rebalances(send=True)
    _make_due(monkeypatch, "one", {"AAPL": 0.5, "MSFT": 0.5})   # its last orders are still open, so it can't trade
    _make_due(monkeypatch, "two", {"AAPL": 1.0})
    before = len(two_strategies.orders)
    assert not script.run_rebalances(send=True)
    assert len(two_strategies.orders) == before + 2
