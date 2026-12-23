"""BacktestingEngine._restrict_to_tradable: removing untradable names must not shrink or blow up the book."""
import sys
from pathlib import Path

import numpy as np

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from simulation.backtesting_engine import BacktestingEngine

restrict = BacktestingEngine._restrict_to_tradable


def test_market_neutral_book_survives_solver_leftovers():
    weights = np.array([-1.75e-5] + [0.25] * 4 + [-0.25] * 4 + [1.75e-5])
    tradable = np.array([False] + [True] * 9)
    out = restrict(weights, tradable, None)
    assert out[0] == 0
    np.testing.assert_allclose(np.abs(out).sum(), 2.0, atol=1e-3)


def test_long_only_rescales_to_stay_invested():
    weights = np.array([0.1] + [0.225] * 4)
    out = restrict(weights, np.array([False] + [True] * 4), None)
    assert out[0] == 0
    np.testing.assert_allclose(out.sum(), 1.0)


def test_low_net_book_is_not_rescaled():
    weights = np.array([0.04] + [0.24] * 4 + [-0.95 / 4] * 4)
    out = restrict(weights, np.array([False] + [True] * 8), None)
    np.testing.assert_allclose(out[1:], weights[1:])


def test_freed_weight_goes_to_cash():
    weights = np.array([0.1, 0.6, 0.3])          # last is CASH
    out = restrict(weights, np.array([False, True, True]), 2)
    np.testing.assert_allclose(out, [0.0, 0.6, 0.4])


def test_kept_net_of_floating_point_residue_is_not_divided_by():
    weights = np.array([1.0, 0.1, 0.2, -0.3])     # the kept names net to ~5.6e-17, not 0
    out = restrict(weights, np.array([False, True, True, True]), None)
    np.testing.assert_allclose(out, [0.0, 0.1, 0.2, -0.3])
