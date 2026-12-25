from datetime import date

import pytest

from infrastructure.deployment_data_gateway import DeploymentDataGateway
from models.deployment import next_rebalance_date

CONFIG = {
    "market_store_config": {"start_date": "2010-01-01"},
    "strategies": [{"name": "09_qvr_q_tax", "rebalance_problem": {"rebalance_frequency": "quarterly"}}],
}
RESULT = {
    "reason": "initial", "as_of": "2026-12-23", "computed_at": "2026-12-24T12:02:44",
    "submitted_at": "2026-12-24T12:12:57", "target_weights": {"AAA": 0.6, "BBB": 0.4},
    "orders": [{"symbol": "AAA", "side": "buy", "quantity": 6.0, "estimated_value": 600.0}],
}


@pytest.fixture
def gateway(tmp_path):
    return DeploymentDataGateway(tmp_path / "deployed", tmp_path / "rebalances")


def test_create_saves_a_pending_deployment_that_is_still_a_config(gateway):
    d = gateway.create(CONFIG)
    assert d.status == "pending" and d.schedule == "quarterly" and d.inception_date is None
    assert len(d.config_hash) == 12
    loaded = gateway.get("09_qvr_q_tax")
    assert loaded.status == "pending" and loaded.config == CONFIG   # config round-trips untouched


def test_first_submission_activates_and_sets_the_dates(gateway):
    gateway.create(CONFIG)
    gateway.record_submission("09_qvr_q_tax", RESULT, acks=[{"id": "o1", "symbol": "AAA", "status": "accepted"}])
    d = gateway.get("09_qvr_q_tax")
    assert d.status == "active"
    assert d.inception_date == d.last_rebalance == date(2026, 12, 24)
    assert d.next_rebalance == date(2027, 1, 4)    # Jan 1 is an NYSE holiday
    assert gateway.latest_targets("09_qvr_q_tax") == {"AAA": 0.6, "BBB": 0.4}


def test_later_submissions_keep_the_inception_date_and_the_history(gateway):
    gateway.create(CONFIG)
    gateway.record_submission("09_qvr_q_tax", RESULT, acks=[])
    later = dict(RESULT, reason="manual", submitted_at="2027-01-04T10:00:00", target_weights={"AAA": 1.0})
    gateway.record_submission("09_qvr_q_tax", later, acks=[], error="broker stopped at BBB")
    d = gateway.get("09_qvr_q_tax")
    assert d.inception_date == date(2026, 12, 24) and d.last_rebalance == date(2027, 1, 4)
    history = gateway.rebalances("09_qvr_q_tax")
    assert [r.reason for r in history] == ["initial", "manual"]
    assert history[-1].status == "partial" and history[-1].error == "broker stopped at BBB"
    assert gateway.latest_targets("09_qvr_q_tax") == {"AAA": 1.0}


def test_an_active_deployment_cannot_be_created_again_but_a_pending_one_can(gateway):
    gateway.create(CONFIG)
    gateway.create(CONFIG)                      # pending: a cancelled deploy can be redone
    gateway.record_submission("09_qvr_q_tax", RESULT, acks=[])
    with pytest.raises(ValueError, match="already deployed"):
        gateway.create(CONFIG)


def test_a_plain_config_file_is_not_a_deployment_until_created(gateway, tmp_path):
    (tmp_path / "deployed").mkdir()
    (tmp_path / "deployed" / "09_qvr_q_tax.json").write_text('{"market_store_config": {}, "strategies": []}')
    assert gateway.get("09_qvr_q_tax") is None and gateway.list() == []
    gateway.create(CONFIG)
    assert [d.name for d in gateway.list()] == ["09_qvr_q_tax"]


def test_next_rebalance_dates():
    assert next_rebalance_date("quarterly", date(2026, 12, 24)) == date(2027, 1, 4)
    assert next_rebalance_date("quarterly", date(2027, 1, 4)) == date(2027, 4, 1)
    assert next_rebalance_date("monthly", date(2026, 12, 24)) == date(2027, 1, 4)
    assert next_rebalance_date("unknown", date(2026, 12, 24)) is None
