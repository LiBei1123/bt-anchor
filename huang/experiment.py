"""Local research: python -m huang.experiment --workers 4"""
import argparse, itertools, json, time, subprocess, shutil
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from evidence.bt_evidence import write_csv, write_canonical_json

def backtest(frame, strategy, params, start, end, fee_bps=10, slippage_bps=5):
    if strategy not in {"ma", "rsi", "buy_hold"}: raise ValueError("Unknown strategy")
    if fee_bps < 0 or slippage_bps < 0: raise ValueError("Negative costs")
    f=frame.sort_values("date").copy(); c=f.close
    if strategy=="ma":
        signal=(c.rolling(params["fast"]).mean()>c.rolling(params["slow"]).mean()).astype(int)
    elif strategy=="rsi":
        delta=c.diff(); up=delta.clip(lower=0).ewm(alpha=1/params["period"],adjust=False,min_periods=params["period"]).mean()
        down=(-delta.clip(upper=0)).ewm(alpha=1/params["period"],adjust=False,min_periods=params["period"]).mean()
        rsi=100-100/(1+up/down); signal=[]; state=0
        for value in rsi:
            if value<params["low"]: state=1
            elif value>params["high"]: state=0
            signal.append(state)
        signal=pd.Series(signal,index=f.index)
    else: signal=pd.Series(1,index=f.index)
    f["target"]=signal.shift(1).fillna(0)
    f["signal_date"]=f.date.shift(1)
    cash=100000.; qty=0.; trades=[]; equity=[]; fee=fee_bps/10000; slip=slippage_bps/10000
    for r in f[(f.date>=start)&(f.date<=end)].itertuples():
        if not r.filled:
            if r.target and qty==0:
                price=r.open*(1+slip); qty=cash/(price*(1+fee)); cost=qty*price; cash-=cost*(1+fee)
                trades.append([r.date,r.asset,"BUY",qty,price,cost*fee,r.signal_date])
            elif not r.target and qty>0:
                price=r.open*(1-slip); value=qty*price; cash+=value*(1-fee)
                trades.append([r.date,r.asset,"SELL",qty,price,value*fee,r.signal_date]); qty=0.
        equity.append([r.date,cash+qty*r.close,cash,qty])
    e=pd.DataFrame(equity,columns=["date","nav","cash","qty"])
    nav=np.r_[100000.,e.nav.to_numpy()]; ret=nav[1:]/nav[:-1]-1; vol=float(np.std(ret,ddof=1)) if len(ret)>1 else 0.
    metrics=dict(total_return=float(nav[-1]/nav[0]-1),cagr=float((nav[-1]/nav[0])**(252/len(ret))-1),ann_vol=vol*np.sqrt(252),sharpe=float(np.mean(ret)/vol*np.sqrt(252)) if vol else 0.,max_drawdown=float(np.min(nav/np.maximum.accumulate(nav)-1)),n_trades=len(trades))
    return e,trades,metrics

def job(task):
    asset,strategy=task; frame=pd.read_csv("data/processed/prices_aligned_long.csv"); frame=frame[frame.asset==asset].reset_index(drop=True)
    grid=([dict(fast=a,slow=b) for a,b in itertools.product([5,10,20],[50,100,200])] if strategy=="ma" else [dict(period=p,low=l,high=h) for p,l,h in itertools.product([7,14,21],[20,30],[70,80])] if strategy=="rsi" else [{}])
    trials=[]; begin=time.perf_counter()
    for i,param in enumerate(grid):
        tick=time.perf_counter(); _,_,m=backtest(frame,strategy,param,"2018-01-02","2023-12-31")
        trials.append([i,json.dumps(param,sort_keys=True),m["sharpe"]])
    best=max(range(len(grid)),key=lambda i:trials[i][2]); param=grid[best]; out=Path("experiments/huang")/asset/strategy
    write_csv(trials,out/"trials.csv",header=["trial","param_json","score"])
    for split,start,end in [("in_sample","2018-01-02","2023-12-31"),("out_of_sample","2024-01-01","2026-10-30")]:
        tick=time.perf_counter(); e,t,m=backtest(frame,strategy,param,start,end); elapsed=time.perf_counter()-tick
        d=out/split; write_csv(e,d/"equity.csv",float_decimals=10); write_csv(t,d/"trades.csv",header=["date","asset","side","qty","price","fee","signal_date"]); write_canonical_json(m,d/"metrics.json")
        write_canonical_json(dict(strategy=strategy,asset=asset,parameters=param,fee_bps=10,slippage_bps=5,fill="next_open",start=start,end=end,split=split,initial_cash=100000,status="development",warmup="past observations only; fresh cash at split",terminal="mark to close; no forced liquidation"),d/"params.json")
    write_canonical_json(dict(total_seconds=time.perf_counter()-begin,last_backtest_seconds=elapsed),out/"timing.json")
    return [asset,strategy,json.dumps(param,sort_keys=True),m["total_return"],m["sharpe"],m["max_drawdown"]]

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--workers",type=int,default=4); args=ap.parse_args()
    subprocess.run([__import__("sys").executable,"data/make_manifest.py","--check"],check=True)
    t=time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool: results=list(pool.map(job,itertools.product(["BTC","ETH","SPY","QQQ"],["ma","rsi","buy_hold"])))
    write_csv(results,"experiments/huang/summary.csv",header=["asset","strategy","selected_params","oos_return","oos_sharpe","oos_max_drawdown"])
    write_canonical_json(dict(wall_seconds=time.perf_counter()-t,workers=args.workers,selection="IS Sharpe; deterministic first tie",split="2024-01-01",claude="not installed; predefined grid; no OOS range selection"),"experiments/huang/experiment.json")
    print(pd.DataFrame(results).to_string(index=False)); print("Wall seconds:",time.perf_counter()-t)
if __name__=="__main__": main()
