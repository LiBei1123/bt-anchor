import numpy as np
import pandas as pd
import pytest
from huang.portfolio import portfolio


def prices():
    rows=[]
    for asset, values in [("A",[10.,12.,8.,15.]),("B",[20.,18.,22.,25.])]:
        for i,v in enumerate(values):
            rows.append([f"2024-01-0{i+1}",asset,v,v,False])
    return pd.DataFrame(rows,columns=["date","asset","open","close","filled"])


def run(cash=120000.):
    return portfolio(prices(),{(a,s):({"fast":1,"slow":2} if s=="ma" else {}) for a in ["A","B"] for s in ["ma","buy_hold"]},"2024-01-01","2024-01-04",cash,assets=("A","B"),strategies=("ma","buy_hold"))


def test_equal_budget_accounting_and_trade_cashflows():
    r=run()
    assert len(r["allocations"])==4
    assert np.allclose(r["allocations"].initial_cash,30000)
    assert r["equity"].nav.iloc[0]==pytest.approx(120000)
    assert np.allclose(r["equity"].nav,r["equity"].cash+r["equity"].position_value)
    assert np.allclose(r["equity"].nav,r["strategy_equity"].groupby("date").nav.sum())
    for key,g in r["sleeve_equity"].groupby(["strategy","asset"]):
        cash=30000.; qty=0.
        for row in g.itertuples():
            t=r["trades"]
            for order in t[(t.strategy==key[0])&(t.asset==key[1])&(t.date==row.date)].itertuples():
                assert order.signal_date < order.date
                if order.side=="BUY": cash-=order.notional+order.fee; qty+=order.qty
                else: cash+=order.notional-order.fee; qty-=order.qty
            assert row.cash==pytest.approx(cash,abs=1e-8)
            assert row.qty==pytest.approx(qty,abs=1e-8)


def test_capital_scaling_and_determinism():
    a,b=run(),run(240000.)
    assert np.allclose(a["equity"].nav*2,b["equity"].nav)
    assert a["metrics"]["total_return"]==pytest.approx(b["metrics"]["total_return"])
    assert np.allclose(a["trades"].fee*2,b["trades"].fee)
    for key in ["equity","trades","strategy_equity","sleeve_equity"]:
        pd.testing.assert_frame_equal(a[key],run()[key])


def test_reject_missing_calendar_and_invalid_capital():
    p=prices(); selected={(a,"buy_hold"):{} for a in ["A","B"]}
    with pytest.raises(ValueError,match="calendars"):
        portfolio(p.drop(p.index[-1]),selected,"2024-01-01","2024-01-04",assets=("A","B"),strategies=("buy_hold",))
    with pytest.raises(ValueError,match="positive"):
        run(0)
