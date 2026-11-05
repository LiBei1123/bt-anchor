"""Step 1b — clean the raw bars and align crypto (7 days/week) with ETFs (NYSE days).

    python3 data/clean_align.py

Input : data/raw/*.csv (from download_data.py)
Output: data/processed/
  prices_aligned_long.csv   date,asset,open,high,low,close,volume,filled
                            -> NYSE trading days only, all 4 assets, ETF prices
                               dividend/split-ADJUSTED (total return). MAIN FILE.
  close_aligned_wide.csv    date,BTC,ETH,SPY,QQQ   (adjusted closes, same dates)
                            -> for correlation / risk-parity (Xue)
  crypto_native_long.csv    date,asset,open,high,low,close,volume
                            -> BTC/ETH every calendar day (crypto-only strategies)
  data_quality_report.md    what was checked, fixed, flagged

Alignment rule (spec'd so every member uses the same convention):
  * Calendar = dates where BOTH SPY and QQQ traded (NYSE sessions).
  * Crypto bar for date D = Binance UTC candle of D (00:00–24:00 UTC). Its close
    (00:00 UTC D+1) is AFTER the US close of D (20:00/21:00 UTC) and BEFORE the
    US open of D+1 (13:30/14:30 UTC), so "signal on close D, fill at open D+1"
    has no look-ahead for any asset.
  * If a crypto candle is missing on a trading day, carry the previous close
    forward (O=H=L=C=prev close, volume 0) and set filled=true. Never back-fill.
  * Monday crypto returns therefore include the weekend move — that is real.
"""
from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evidence.bt_evidence import write_csv  # noqa: E402

RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed"
JUMP = {"BTC": 0.40, "ETH": 0.50, "SPY": 0.12, "QQQ": 0.15}   # |log return| flag thresholds
report: list[str] = []


def log(s: str = ""):
    report.append(s)
    print(s)


def load(asset: str, meta: dict) -> pd.DataFrame:
    df = pd.read_csv(RAW / meta["assets"][asset]["file"], parse_dates=["date"])
    df["date"] = df["date"].dt.date
    return df


def basic_clean(df: pd.DataFrame, asset: str) -> pd.DataFrame:
    n0 = len(df)
    df = df.sort_values("date")
    dup = df["date"].duplicated(keep="last")
    if dup.any():
        log(f"- {asset}: dropped {int(dup.sum())} duplicate dates (kept last): "
            f"{', '.join(map(str, df.loc[dup, 'date'].head(5)))}")
    df = df[~dup]
    bad = df[["open", "high", "low", "close"]].isna().any(axis=1) | (df[["open", "high", "low", "close"]] <= 0).any(axis=1)
    if bad.any():
        log(f"- {asset}: dropped {int(bad.sum())} rows with missing/non-positive prices: "
            f"{', '.join(map(str, df.loc[bad, 'date'].head(5)))}")
    df = df[~bad].copy()
    # OHLC consistency: repair high/low envelope only (do not touch open/close)
    hi = df[["open", "close", "high"]].max(axis=1)
    lo = df[["open", "close", "low"]].min(axis=1)
    nfix = int(((hi != df["high"]) | (lo != df["low"])).sum())
    if nfix:
        log(f"- {asset}: {nfix} rows had high<max(open,close) or low>min(open,close); "
            f"high/low widened to enclose open/close")
        df["high"], df["low"] = hi, lo
    if (df["volume"] < 0).any():
        raise ValueError(f"{asset}: negative volume")
    log(f"- {asset}: {n0} raw rows -> {len(df)} clean rows, {df['date'].min()} .. {df['date'].max()}")
    return df.reset_index(drop=True)


def flag_jumps(df: pd.DataFrame, asset: str, col: str = "close"):
    import numpy as np
    r = np.log(df[col]).diff()
    big = df.loc[r.abs() > JUMP[asset], "date"]
    if len(big):
        log(f"- {asset}: {len(big)} daily |log return| > {JUMP[asset]:.0%} (FLAGGED, not removed — "
            f"check they are real): {', '.join(f'{d} ({r[i]:+.1%})' for i, d in big.items())}")
    else:
        log(f"- {asset}: no daily |log return| > {JUMP[asset]:.0%}")


def adjust_equity(df: pd.DataFrame, asset: str) -> pd.DataFrame:
    f = df["adj_close"] / df["close"]
    if f.isna().any() or (f <= 0).any():
        raise ValueError(f"{asset}: bad adj_close")
    out = df.copy()
    for c in ["open", "high", "low", "close"]:
        out[c] = df[c] * f
    log(f"- {asset}: adjusted by adj_close/close (factor {f.iloc[0]:.4f} at start -> {f.iloc[-1]:.4f} at end); "
        f"{int((df['dividends'] > 0).sum())} dividend days, {int((df['split_ratio'] != 1).sum())} split days")
    return out


def main():
    meta = json.loads((RAW / "download_meta.json").read_text("utf-8"))
    log("# Data quality report\n")
    log(f"Raw download: {meta['downloaded_at_utc']} (requested {meta['requested_start']} .. {meta['requested_end']})\n")
    for a, m in meta["assets"].items():
        log(f"- **{a}**: {m['source']}, {m['quote_currency']}, file `{m['file']}`")
    log("\n## 1. Cleaning")
    crypto = {a: basic_clean(load(a, meta), a) for a in ["BTC", "ETH"]}
    equity = {a: basic_clean(load(a, meta), a) for a in ["SPY", "QQQ"]}

    log("\n## 2. Gaps")
    for a, df in crypto.items():
        full = pd.date_range(df["date"].min(), df["date"].max(), freq="D").date
        miss = sorted(set(full) - set(df["date"]))
        log(f"- {a}: {len(miss)} missing calendar days" + (f": {', '.join(map(str, miss[:10]))}" if miss else ""))
    only_spy = set(equity["SPY"]["date"]) ^ set(equity["QQQ"]["date"])
    log(f"- SPY vs QQQ: {len(only_spy)} dates present in only one of them"
        + (f": {', '.join(map(str, sorted(only_spy)[:10]))}" if only_spy else ""))
    for a, df in equity.items():
        wk = sum(1 for d in df["date"] if d.weekday() >= 5)
        if wk:
            log(f"- {a}: WARNING {wk} weekend dates")
        gaps = [(d0, d1) for d0, d1 in zip(df["date"][:-1], df["date"][1:]) if (d1 - d0).days > 4]
        log(f"- {a}: {len(gaps)} gaps > 4 calendar days" + (f": {gaps[:5]}" if gaps else ""))

    log("\n## 3. Outliers (flag only)")
    for a, df in {**crypto, **equity}.items():
        flag_jumps(df, a)

    log("\n## 4. ETF dividend/split adjustment")
    eq_adj = {a: adjust_equity(df, a) for a, df in equity.items()}

    log("\n## 5. Alignment")
    cal = sorted(set(eq_adj["SPY"]["date"]) & set(eq_adj["QQQ"]["date"]))
    log(f"- trading calendar: {len(cal)} NYSE sessions {cal[0]} .. {cal[-1]}")
    rows = []
    for a in ["BTC", "ETH", "SPY", "QQQ"]:
        src = (crypto[a] if a in crypto else eq_adj[a]).set_index("date")
        prev_close, nfill = None, 0
        for d in cal:
            if d in src.index:
                r = src.loc[d]
                rows.append([d, a, r.open, r.high, r.low, r.close, float(r.volume), False])
                prev_close = r.close
            else:
                if prev_close is None:
                    raise ValueError(f"{a} has no data on/before first calendar day {d}")
                rows.append([d, a, prev_close, prev_close, prev_close, prev_close, 0.0, True])
                nfill += 1
        log(f"- {a}: {nfill} trading days forward-filled")
    long = pd.DataFrame(rows, columns=["date", "asset", "open", "high", "low", "close", "volume", "filled"])
    long = long.sort_values(["date", "asset"]).reset_index(drop=True)
    wide = long.pivot(index="date", columns="asset", values="close")[["BTC", "ETH", "SPY", "QQQ"]].reset_index()
    native = pd.concat([crypto[a].assign(asset=a)[["date", "asset", "open", "high", "low", "close", "volume"]]
                        for a in ["BTC", "ETH"]]).sort_values(["date", "asset"]).reset_index(drop=True)

    OUT.mkdir(parents=True, exist_ok=True)
    write_csv(long, OUT / "prices_aligned_long.csv", float_decimals=8)
    write_csv(wide, OUT / "close_aligned_wide.csv", float_decimals=8)
    write_csv(native, OUT / "crypto_native_long.csv", float_decimals=8)
    log(f"\n## 6. Output\n- prices_aligned_long.csv: {len(long)} rows ({len(cal)} days x 4 assets)")
    log(f"- close_aligned_wide.csv: {len(wide)} rows")
    log(f"- crypto_native_long.csv: {len(native)} rows")
    (OUT / "data_quality_report.md").write_bytes(("\n".join(report) + "\n").encode("utf-8"))
    print("\nNext:  python3 data/make_manifest.py")


if __name__ == "__main__":
    main()
