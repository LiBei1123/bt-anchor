"""Compare prepared same-asset, UTC-day, USD-normalized close CSVs.

Inputs use date (YYYY-MM-DD) and close_usd. Preserve the raw responses and
conversion source separately. The resulting gap includes venue and token basis.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def load_close(path, column):
    frame = pd.read_csv(path, usecols=["date", "close_usd"])
    dates = pd.to_datetime(frame.date, format="%Y-%m-%d", errors="raise")
    if (frame.empty or dates.isna().any() or dates.duplicated().any()
            or not np.isfinite(frame.close_usd).all() or frame.close_usd.le(0).any()):
        raise ValueError(f"Need unique UTC dates and positive finite closes in {path}")
    return frame.assign(date=dates).rename(columns={"close_usd": column})


def compare(birdeye, okx):
    left, right = load_close(birdeye, "birdeye"), load_close(okx, "okx")
    paired = left.merge(right, on="date", validate="one_to_one").sort_values("date")
    if paired.empty:
        raise ValueError("No matching UTC dates")
    paired["gap_bps"] = 10000 * (paired.birdeye / paired.okx - 1)
    absolute = paired.gap_bps.abs()
    summary = {"birdeye_days": len(left), "okx_days": len(right), "overlap_days": len(paired),
               "start": paired.date.iloc[0].date().isoformat(), "end": paired.date.iloc[-1].date().isoformat(),
               "mean_signed_bps": paired.gap_bps.mean(),
               "median_abs_bps": absolute.median(), "p95_abs_bps": absolute.quantile(.95)}
    return paired, summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("birdeye", type=Path)
    parser.add_argument("okx", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paired, summary = compare(args.birdeye, args.okx)
    with args.output.open("x") as output:
        paired.to_csv(output, index=False, date_format="%Y-%m-%d")
    print(pd.Series(summary).to_string())
