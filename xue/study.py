"""Run at the project root: python -m xue.study --output PATH."""
import argparse
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import linkage
from scipy.spatial.distance import squareform

from huang.portfolio import ASSETS, STRATEGIES, portfolio
from huang.experiment import backtest
from xue.risk import allocations
from xue.plots import figures

IS = ("2022-01-01", "2024-12-31")
OOS = ("2025-01-01", "2025-12-31")
WINDOW = 60
CASH = 100000
LABELS = ("equal", "inverse_vol", "erc")


def record(frame, path):
    frame.to_csv(path, index=False, float_format="%.10f")


def select(prices, root):
    # Reuse formal grid and its order from the preserved per-strategy trial logs.
    stamp = "20261107T130338Z"
    selected, rows = {}, []
    for asset in ASSETS:
        frame = prices[prices.asset.eq(asset)]
        for strategy in STRATEGIES:
            path = root / "runs" / f"huang_{asset.lower()}_{strategy}__{stamp}__0001" / "trials.csv"
            grid = pd.read_csv(path).sort_values("trial")
            scores = []
            for row in grid.itertuples():
                params = json.loads(row.param_json)
                score = backtest(frame, strategy, params, *IS)[2]["sharpe"]
                scores.append(score)
                rows.append((asset, strategy, row.trial, row.param_json, score))
            selected[asset, strategy] = json.loads(grid.iloc[int(np.argmax(scores))].param_json)
    return selected, pd.DataFrame(rows, columns=["asset", "strategy", "trial", "parameters", "sharpe"])


def metrics(nav, base):
    values = np.r_[base, nav.to_numpy()]
    daily = values[1:] / values[:-1] - 1
    sd = daily.std(ddof=1)
    return dict(sessions=len(nav), total_return=values[-1]/base-1,
                cagr=(values[-1]/base)**(252/len(daily))-1,
                ann_vol=sd*np.sqrt(252), sharpe=daily.mean()/sd*np.sqrt(252) if sd else 0.,
                max_drawdown=np.min(values/np.maximum.accumulate(values)-1))


def study(root, out):
    subprocess.run([sys.executable, "data/make_manifest.py", "--check"], cwd=root, check=True)
    out.mkdir(parents=True)
    start = perf_counter()
    prices = pd.read_csv(root / "data/processed/prices_aligned_long.csv")
    close = pd.read_csv(root / "data/processed/close_aligned_wide.csv", index_col="date").loc[:, list(ASSETS)]
    returns = close.pct_change(fill_method=None).dropna()
    selected, trials = select(prices, root)
    record(trials, out / "trials.csv")
    record(pd.DataFrame([(a, s, json.dumps(p, sort_keys=True)) for (a, s), p in selected.items()],
                        columns=["asset", "strategy", "parameters"]), out / "locked_parameters.csv")

    panel = returns.loc[IS[0]:OOS[1]]
    corr = panel.corr()
    distance = np.sqrt(np.clip((1 - corr.to_numpy()) / 2, 0, 1))
    np.fill_diagonal(distance, 0)
    clusters = linkage(squareform(distance), method="average")
    rolling = pd.DataFrame({f"{a}-{b}": returns[a].rolling(WINDOW).corr(returns[b])
                            for a, b in combinations(ASSETS, 2)}).loc[panel.index]
    correlation_rows = pd.concat({name: r.corr() for name, r in
                                  [("2022–2025", panel)] + [(str(y), panel.loc[f"{y}-01-01":f"{y}-12-31"])
                                                           for y in range(2022, 2026)]}, names=["period", "asset"])
    record(correlation_rows.reset_index(), out / "correlations.csv")
    record(rolling.reset_index(), out / "rolling_correlations.csv")
    record(pd.DataFrame(clusters, columns=["left", "right", "distance", "count"]), out / "clusters.csv")

    results, accounts, logs, allocation_rows = [], [], [], []
    for split, (first, last) in [("IS", IS), ("OOS", OOS)]:
        history = returns.loc[returns.index < first].tail(WINDOW)
        if len(history) != WINDOW:
            raise ValueError(f"Insufficient allocation history for {split}")
        weights, shares = allocations(history)
        base = portfolio(prices, selected, first, last, initial_cash=CASH)
        sleeves = base["sleeve_equity"]
        trades = base["trades"]
        opens = prices[["date", "asset", "open"]]
        trades = trades.merge(opens, on=["date", "asset"], validate="many_to_one")
        trades["slippage"] = trades.qty * (trades.price - trades.open).abs()

        for method in LABELS:
            weight = weights[method]
            for asset in ASSETS:
                allocation_rows.append((split, history.index[0], history.index[-1],
                                        method, asset, weight[asset], shares.loc[asset, method]))
            # Huang uses independent equally funded sleeves with linear costs.
            # Scaling all sleeve balances and quantities yields the same trades
            # as starting that sleeve with the specified budget.
            scaled = sleeves.copy()
            scaled["nav"] *= scaled.asset.map(weight) * len(ASSETS)
            nav = scaled.groupby("date").nav.sum()
            if method == "equal":
                np.testing.assert_allclose(nav, base["equity"].nav, rtol=1e-12)
            fills = trades.copy()
            for column in ["fee", "qty", "notional", "slippage"]:
                fills[column] *= fills.asset.map(weight) * len(ASSETS)
            logs.append(fills.assign(split=split, method=method))
            drawdown = nav / nav.cummax().clip(lower=CASH) - 1
            accounts.append(pd.DataFrame({"date": nav.index, "split": split, "method": method,
                                          "nav": nav.values, "drawdown": drawdown.values}))
            for year in sorted({date[:4] for date in nav.index}):
                annual = nav.loc[year+"-01-01":year+"-12-31"]
                previous = nav.loc[nav.index < annual.index[0]]
                year_base = previous.iloc[-1] if len(previous) else CASH
                flow = fills[fills.date.str.startswith(year)]
                results.append(dict(year=int(year), split=split, method=method,
                                    **metrics(annual, year_base), trades=len(flow),
                                    fees=flow.fee.sum(), slippage=flow.slippage.sum()))
    result, navs = pd.DataFrame(results), pd.concat(accounts, ignore_index=True)
    alloc = pd.DataFrame(allocation_rows, columns=["split", "window_start", "window_end",
                                                  "method", "asset", "weight", "risk_share"])
    record(result, out / "annual_metrics.csv")
    record(navs, out / "portfolio_nav.csv")
    record(pd.concat(logs, ignore_index=True), out / "portfolio_trades.csv")
    record(alloc, out / "allocation.csv")

    timing = json.loads((root / "experiments/huang/formal/20261107T130338Z/verification.json").read_text())
    receipts = pd.read_csv(root / "anchors/summary.csv")
    official = receipts[receipts.run_label.str.contains("__20261107T130338Z__")]
    costs = {"formal_packs": len(official), "formal_wall_seconds": timing["wall_seconds"],
             "gas_total": int(official.gas_used.sum()), "gas_median": int(official.gas_used.median()),
             "gas_min": int(official.gas_used.min()), "gas_max": int(official.gas_used.max()),
             "fee_wei": int(official.fee_wei.sum()), "bytes_avg": float(official.pack_bytes.mean()),
             "bytes_min": int(official.pack_bytes.min()), "bytes_max": int(official.pack_bytes.max()),
             "storage_lower_bound_avg_gas": float(official.onchain_storage_gas_lower_bound.mean())}
    figures(out, corr, clusters, rolling, result, navs, alloc)
    costs["analysis_wall_seconds"] = perf_counter() - start
    (out / "cost_summary.json").write_text(json.dumps(costs, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("portfolio_results/xue_analysis"))
    args = parser.parse_args()
    study(Path(__file__).resolve().parents[1], args.output.resolve())
