"""Equal initial capital portfolio; python -m huang.portfolio.

Existing engines use 100000 per sleeve. With fractional positions and purely
proportional fees/slippage, scaling cash, quantity, fees and NAV is exact.
No transfers, leverage or periodic rebalancing are introduced.
"""
import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path
import numpy as np
import pandas as pd
from evidence.bt_evidence import write_csv, write_canonical_json, write_code_manifest, sha256_file
from huang.experiment import backtest

STRATEGIES = ("ma", "rsi", "buy_hold")
ASSETS = ("BTC", "ETH", "SPY", "QQQ")
TRADE_COLUMNS = ["date", "asset", "side", "qty", "price", "fee", "signal_date"]


def select_parameters(prices):
    """Deterministic grid selection on IS only, independent of saved results."""
    from itertools import product
    selected, trials = {}, []
    for asset in ASSETS:
        frame = prices[prices.asset == asset].reset_index(drop=True)
        for strategy in STRATEGIES:
            grid = ([dict(fast=a, slow=b) for a,b in product([5,10,20],[50,100,200])]
                    if strategy == "ma" else
                    [dict(period=p, low=l, high=h) for p,l,h in product([7,14,21],[20,30],[70,80])]
                    if strategy == "rsi" else [{}])
            scores = []
            for i, params in enumerate(grid):
                _, _, metrics = backtest(frame, strategy, params, "2018-01-02", "2023-12-31")
                score = metrics["sharpe"]
                scores.append(score)
                trials.append([asset, strategy, i, json.dumps(params, sort_keys=True), score])
            selected[(asset, strategy)] = grid[max(range(len(scores)), key=scores.__getitem__)]
    return selected, pd.DataFrame(trials, columns=["asset", "strategy", "trial", "param_json", "score"])


def portfolio(prices, selected, start, end, initial_cash=100000.,
              assets=ASSETS, strategies=STRATEGIES, fee_bps=10, slippage_bps=5):
    if not math.isfinite(initial_cash) or initial_cash <= 0:
        raise ValueError("initial_cash must be finite and positive")
    if not assets or not strategies or len(set(assets)) != len(assets) or len(set(strategies)) != len(strategies):
        raise ValueError("assets and strategies must be nonempty and unique")
    frames = {}
    expected = None
    for asset in assets:
        frame = prices[prices.asset == asset].sort_values("date").reset_index(drop=True)
        dates = frame.loc[(frame.date >= start) & (frame.date <= end), "date"].tolist()
        if not dates or len(dates) != len(set(dates)):
            raise ValueError("Empty or duplicate calendar: " + asset)
        if expected is not None and dates != expected:
            raise ValueError("Sleeve calendars must match exactly")
        expected = dates
        frames[asset] = frame
    budget = initial_cash / (len(assets) * len(strategies))
    scale = budget / 100000.
    sleeves, trades, allocations = [], [], []
    for strategy in strategies:
        for asset in assets:
            params = selected[(asset, strategy)]
            equity, log, _ = backtest(frames[asset], strategy, params, start, end, fee_bps, slippage_bps)
            equity[["nav", "cash", "qty"]] *= scale
            equity.insert(1, "strategy", strategy)
            equity.insert(2, "asset", asset)
            equity["position_value"] = equity.nav - equity.cash
            sleeves.append(equity)
            log = pd.DataFrame(log, columns=TRADE_COLUMNS)
            log[["qty", "fee"]] = log[["qty", "fee"]].astype(float) * scale
            log.insert(1, "strategy", strategy)
            log["notional"] = log.qty * log.price
            trades.append(log)
            allocations.append([strategy, asset, 1/len(strategies), 1/(len(assets)*len(strategies)), budget, json.dumps(params, sort_keys=True)])
    sleeves = pd.concat(sleeves, ignore_index=True).sort_values(["date", "strategy", "asset"]).reset_index(drop=True)
    trades = pd.concat(trades, ignore_index=True).sort_values(["date", "strategy", "asset"]).reset_index(drop=True)
    strategy_equity = sleeves.groupby(["date", "strategy"], as_index=False)[["nav", "cash", "position_value"]].sum()
    equity = sleeves.groupby("date", as_index=False)[["nav", "cash", "position_value"]].sum()
    equity["nav_unit"] = equity.nav / initial_cash
    equity["daily_return"] = equity.nav / equity.nav.shift(1).fillna(initial_cash) - 1
    nav = np.r_[initial_cash, equity.nav.to_numpy()]
    ret = equity.daily_return.to_numpy()
    vol = float(np.std(ret, ddof=1)) if len(ret)>1 else 0.
    metrics = dict(initial_cash=float(initial_cash), final_nav=float(nav[-1]),
                   total_return=float(nav[-1]/initial_cash-1),
                   cagr=float((nav[-1]/initial_cash)**(252/len(ret))-1),
                   ann_vol=vol*float(np.sqrt(252)),
                   sharpe=float(np.mean(ret)/vol*np.sqrt(252)) if vol else 0.,
                   max_drawdown=float(np.min(nav/np.maximum.accumulate(nav)-1)),
                   n_trades=len(trades), total_fees=float(trades.fee.sum()))
    allocation = pd.DataFrame(allocations, columns=["strategy", "asset", "strategy_initial_weight", "sleeve_initial_weight", "initial_cash", "parameters"])
    return dict(equity=equity, trades=trades, sleeve_equity=sleeves,
                strategy_equity=strategy_equity, allocations=allocation, metrics=metrics)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", default="portfolio_results/huang_equal_weight")
    ap.add_argument("--initial-cash", type=float, default=100000.)
    args = ap.parse_args()
    out = Path(args.output)
    if out.exists():
        raise SystemExit("Refusing to overwrite output: " + str(out))
    subprocess.run([sys.executable, "data/make_manifest.py", "--check"], check=True)
    started = time.perf_counter()
    prices = pd.read_csv("data/processed/prices_aligned_long.csv")
    selected, trials = select_parameters(prices)
    write_csv(trials, out / "trials.csv")
    summaries, timings = [], []
    for split,start,end in [("in_sample","2018-01-02","2023-12-31"),
                            ("out_of_sample","2024-01-01","2026-10-30")]:
        first = None
        d = out / split
        for repeat in range(2):
            tick = time.perf_counter()
            result = portfolio(prices, selected, start, end, args.initial_cash)
            timings.append([split, repeat, time.perf_counter()-tick])
            for key in ["equity", "trades", "sleeve_equity", "strategy_equity", "allocations"]:
                write_csv(result[key], d / (key+".csv"), float_decimals=10)
            write_canonical_json(result["metrics"], d / "metrics.json")
            hashes = {p.name:sha256_file(p) for p in d.iterdir()}
            if first is None:
                first = hashes
            elif hashes != first:
                raise RuntimeError("Portfolio output is not deterministic")
        summaries.append(dict(split=split, **result["metrics"]))
        print(split, result["metrics"])
    write_csv(pd.DataFrame(summaries), out / "summary.csv", float_decimals=10)
    write_csv(timings, out / "timings.csv", header=["split", "repeat", "seconds"], float_decimals=10)
    write_canonical_json(dict(initial_cash=args.initial_cash, strategies=list(STRATEGIES), assets=list(ASSETS),
                             allocation="equal initial strategies; equal initial assets within each strategy", rebalance="none",
                             fee_bps=10, slippage_bps=5, fill="next_aligned_open", annualization=252,
                             selection="IS Sharpe; first tie; fresh 88-candidate grid", is_start="2018-01-02",is_end="2023-12-31",
                             oos_start="2024-01-01",oos_end="2026-10-30", status="development; no clean-commit evidence pack",
                             manifest_sha256=sha256_file("data/manifest.json")), out / "config.json")
    write_code_manifest(out, ["huang/portfolio.py", "huang/experiment.py", "evidence/bt_evidence.py"])
    write_canonical_json(dict(byte_identical=True, repeats_per_split=2, sleeves=12,
                             wall_seconds=time.perf_counter()-started), out / "verification.json")

if __name__ == "__main__":
    main()
