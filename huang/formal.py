"""python -m huang.formal --workers 4; refuse dirty sources."""
import argparse, itertools, json, shutil, subprocess, sys, time
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ProcessPoolExecutor
import pandas as pd
from huang.experiment import backtest
from evidence.bt_evidence import (write_csv, write_canonical_json, write_code_manifest,
    build_pack, check_pack, make_run_label, git_commit, sha256_file)

def worker(task):
    asset,strategy,stamp=task
    frame=pd.read_csv("data/processed/prices_aligned_long.csv")
    frame=frame[frame.asset==asset].reset_index(drop=True)
    grid=([dict(fast=a,slow=b) for a,b in itertools.product([5,10,20],[50,100,200])] if strategy=="ma" else [dict(period=p,low=l,high=h) for p,l,h in itertools.product([7,14,21],[20,30],[70,80])] if strategy=="rsi" else [{}])
    trials=[]; timings=[]
    for i,param in enumerate(grid):
        tick=time.perf_counter(); _,_,m=backtest(frame,strategy,param,"2018-01-02","2023-12-31")
        timings.append([asset,strategy,"trial",i,time.perf_counter()-tick])
        trials.append([i,json.dumps(param,sort_keys=True,separators=(",",":")),m["sharpe"]])
    best=max(range(len(grid)),key=lambda i:trials[i][2]); selected=grid[best]; rows=[]
    for seq,split,start,end in [(1,"in_sample","2018-01-02","2023-12-31"),(2,"out_of_sample","2024-01-01","2026-10-30")]:
        label=f"huang_{asset.lower()}_{strategy}__{stamp}__{seq:04d}"; d=Path("runs")/label
        if d.exists(): raise FileExistsError(d)
        for repeat in range(2):
            tick=time.perf_counter(); e,t,m=backtest(frame,strategy,selected,start,end)
            timings.append([asset,strategy,split,repeat,time.perf_counter()-tick])
            write_canonical_json(dict(spec_version="1.0",run_label=label,strategy_id=strategy,created_utc=stamp,sample=dict(start=start,end=end,split=split),engine=dict(name="huang_bt",version="1.0"),seed=0),d/"run.json")
            write_canonical_json(dict(asset=asset,strategy=strategy,parameters=selected,fee_bps=10,slippage_bps=5,fill="next_open",initial_cash=100000,annualization=252,selection="in_sample_sharpe_first_tie",warmup="prior observations; reset cash and positions at split",terminal="mark_to_close"),d/"params.json")
            shutil.copyfile("data/manifest.json",d/"data_manifest.json")
            write_code_manifest(d,["huang/__init__.py","huang/experiment.py","huang/formal.py","evidence/bt_evidence.py"],".")
            write_csv(e,d/"equity.csv",float_decimals=10)
            write_csv(t,d/"trades.csv",header=["date","asset","side","qty","price","fee","signal_date"])
            write_canonical_json(m,d/"metrics.json")
            write_csv(trials,d/"trials.csv",header=["trial","param_json","score"])
            build_pack(d)
            ok,errors=check_pack(d)
            if not ok: raise RuntimeError(errors)
            hashes={p.name:sha256_file(p) for p in d.iterdir() if p.is_file()}
            if repeat==0: first=hashes
            elif hashes!=first: raise RuntimeError("Non-deterministic pack: "+label)
        rows.append([asset,strategy,split,label,json.dumps(selected,sort_keys=True),m["total_return"],m["sharpe"],m["max_drawdown"],True])
    return rows,timings

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--workers",type=int,default=4); args=ap.parse_args()
    commit=git_commit()
    if not commit or commit.endswith("-dirty"): raise SystemExit("Commit sources before formal execution")
    subprocess.run([sys.executable,"data/make_manifest.py","--check"],check=True)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"); tick=time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results=list(pool.map(worker,[(a,s,stamp) for a,s in itertools.product(["BTC","ETH","SPY","QQQ"],["ma","rsi","buy_hold"])]))
    out=Path("experiments/huang/formal")/stamp
    write_csv([r for rows,_ in results for r in rows],out/"summary.csv",header=["asset","strategy","split","run_label","parameters","total_return","sharpe","max_drawdown","byte_identical"])
    write_csv([r for _,times in results for r in times],out/"timings.csv",header=["asset","strategy","stage","trial_or_repeat","seconds"],float_decimals=10)
    write_canonical_json(dict(commit=commit,workers=args.workers,wall_seconds=time.perf_counter()-tick,packs=24,repeated_pack_checks=24,trials=88,claude="optional; not used"),out/"verification.json")
    print(out); print((out/"verification.json").read_text())
if __name__=="__main__": main()
