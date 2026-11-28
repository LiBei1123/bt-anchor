import numpy as np
import pandas as pd
import pytest

from xue.price_gap import compare
from xue.risk import allocations


def test_risk_allocations():
    rng = np.random.default_rng(81)
    returns = pd.DataFrame(rng.multivariate_normal([0, 0, 0],
                           [[4, 1, 0], [1, 2, .8], [0, .8, 1]], size=1000))
    weights, shares = allocations(returns)
    assert (weights > 0).all().all()
    np.testing.assert_allclose(weights.sum(), 1)
    np.testing.assert_allclose(shares.erc, np.full(3, 1/3), atol=1e-9)
    np.testing.assert_allclose(weights.inverse_vol * returns.std(), 
                               np.repeat((weights.inverse_vol * returns.std()).iloc[0], 3))
    with pytest.raises(ValueError, match="positive definite"):
        allocations(pd.DataFrame({"a": returns[0], "b": returns[0]}))


def test_price_gap_uses_matching_dates(tmp_path):
    left, right = tmp_path / "left.csv", tmp_path / "right.csv"
    left.write_text("date,close_usd\n2025-01-01,101\n2025-01-02,102\n")
    right.write_text("date,close_usd\n2025-01-01,100\n2025-01-03,103\n")
    pairs, stats = compare(left, right)
    assert len(pairs) == stats["overlap_days"] == 1
    assert stats["median_abs_bps"] == pytest.approx(100)
