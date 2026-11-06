import pandas as pd
from huang.experiment import backtest

def test_next_open_costs_and_filled():
    f=pd.DataFrame(dict(date=["2024-01-01","2024-01-02","2024-01-03"],asset=["X"]*3,open=[10.,20.,30.],close=[10.,20.,30.],filled=[False,True,False]))
    e,t,m=backtest(f,"buy_hold",{},"2024-01-01","2024-01-03",10,5)
    assert len(t)==1 and t[0][0]=="2024-01-03"
    assert t[0][6]=="2024-01-02"
    assert abs(t[0][4]-30.015)<1e-10
    assert abs(t[0][3]*t[0][4]+t[0][5]-100000)<1e-8
    assert e.nav.iloc[0]==100000 and e.nav.iloc[-1]<100000

def test_future_prices_do_not_change_past():
    f=pd.DataFrame(dict(date=[f"2024-01-0{i}" for i in range(1,7)],asset=["X"]*6,open=[10.,11.,12.,9.,15.,16.],close=[10.,11.,12.,9.,15.,16.],filled=[False]*6))
    a,t,_=backtest(f,"ma",dict(fast=1,slow=2),"2024-01-01","2024-01-06")
    f.loc[5,["open","close"]]=1000
    b,u,_=backtest(f,"ma",dict(fast=1,slow=2),"2024-01-01","2024-01-06")
    pd.testing.assert_frame_equal(a.iloc[:5],b.iloc[:5])
    assert t[:2]==u[:2]
