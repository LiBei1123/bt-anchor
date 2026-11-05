"""Step 1a — download raw daily bars for BTC, ETH, SPY, QQQ.

Run ONCE on a machine with internet (e.g. your Mac Terminal):
    python3 data/download_data.py                  # 2018-01-01 .. 2026-10-30
    python3 data/download_data.py --end 2026-11-27 # different end date

Writes data/raw/*.csv (unchanged values, deterministic formatting) and
data/raw/download_meta.json. After that, NEVER re-download for the official
snapshot: Yahoo revises adjusted prices over time, so a re-download can give
different bytes and a different SHA-256. Freeze the files and share them.

Sources
  BTC, ETH : Binance spot klines BTCUSDT / ETHUSDT, interval 1d, candles are
             00:00–24:00 UTC. Quoted in USDT (not USD) — documented in README.
  SPY, QQQ : Yahoo Finance daily bars (raw OHLC + Adj Close + dividends/splits).
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evidence.bt_evidence import write_canonical_json, write_csv  # noqa: E402

RAW = ROOT / "data" / "raw"
UA = {"User-Agent": "Mozilla/5.0 (MSBD5017 course project data download)"}
BINANCE_HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"]
CRYPTO = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
EQUITY = {"SPY": "SPY", "QQQ": "QQQ"}
RAW_EQ_HEADER = ["date", "open", "high", "low", "close", "adj_close", "volume", "dividends", "split_ratio"]
RAW_CR_HEADER = ["date", "open", "high", "low", "close", "volume", "quote_volume", "num_trades"]


def http_json(url: str, retries: int = 4):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"GET failed after {retries} tries: {url}\n  {last}")


# ------------------------------------------------------------------ Binance
def fetch_binance(symbol: str, start: date, end: date) -> tuple[list, str]:
    start_ms = int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp() * 1000)
    end_ms = int(datetime(end.year, end.month, end.day, tzinfo=timezone.utc).timestamp() * 1000)
    for host in BINANCE_HOSTS:
        try:
            rows, cur = [], start_ms
            while cur <= end_ms:
                q = urllib.parse.urlencode({"symbol": symbol, "interval": "1d", "startTime": cur,
                                            "endTime": end_ms + 86_399_999, "limit": 1000})
                batch = http_json(f"{host}/api/v3/klines?{q}")
                if not batch:
                    break
                rows.extend(batch)
                cur = batch[-1][0] + 86_400_000
                time.sleep(0.3)
            return rows, host
        except Exception as e:  # noqa: BLE001
            print(f"  {host} failed for {symbol}: {e}; trying next host")
    raise RuntimeError(f"all Binance hosts failed for {symbol}")


def binance_to_rows(klines: list) -> list[list]:
    out, now_ms = [], int(time.time() * 1000)
    for k in klines:
        open_ms, o, h, l, c, v, close_ms, qv, n = k[0], k[1], k[2], k[3], k[4], k[5], k[6], k[7], k[8]
        if close_ms > now_ms:          # skip the still-open candle
            continue
        d = datetime.fromtimestamp(open_ms / 1000, tz=timezone.utc).date()
        out.append([d, float(o), float(h), float(l), float(c), float(v), float(qv), int(n)])
    return out


# -------------------------------------------------------------------- Yahoo
def fetch_yahoo_yfinance(ticker: str, start: date, end: date) -> list[list]:
    import yfinance as yf  # type: ignore
    df = yf.Ticker(ticker).history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                                   interval="1d", auto_adjust=False, actions=True)
    if df is None or df.empty:
        raise RuntimeError("yfinance returned no rows")
    rows = []
    for ts, r in df.iterrows():
        split = float(r.get("Stock Splits", 0.0) or 0.0)
        rows.append([ts.date(), float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"]),
                     float(r["Adj Close"]), float(r["Volume"]), float(r.get("Dividends", 0.0) or 0.0),
                     split if split else 1.0])
    return rows


def fetch_yahoo_chart(ticker: str, start: date, end: date) -> list[list]:
    """Fallback without yfinance: Yahoo v8 chart API."""
    p1 = int(datetime(start.year, start.month, start.day, tzinfo=timezone.utc).timestamp())
    p2 = int(datetime(end.year, end.month, end.day, tzinfo=timezone.utc).timestamp()) + 86_400
    q = urllib.parse.urlencode({"period1": p1, "period2": p2, "interval": "1d",
                                "events": "div,splits", "includeAdjustedClose": "true"})
    j = http_json(f"https://query2.finance.yahoo.com/v8/finance/chart/{ticker}?{q}")
    res = j["chart"]["result"][0]
    tz_off = res["meta"].get("gmtoffset", -14400)
    quote, adj = res["indicators"]["quote"][0], res["indicators"]["adjclose"][0]["adjclose"]
    divs = {int(k): v["amount"] for k, v in res.get("events", {}).get("dividends", {}).items()}
    splits = {int(k): v["numerator"] / v["denominator"] for k, v in res.get("events", {}).get("splits", {}).items()}
    rows = []
    for i, t in enumerate(res["timestamp"]):
        if quote["close"][i] is None:
            continue
        d = datetime.fromtimestamp(t + tz_off, tz=timezone.utc).date()
        rows.append([d, quote["open"][i], quote["high"][i], quote["low"][i], quote["close"][i], adj[i],
                     float(quote["volume"][i] or 0), float(divs.get(t, 0.0)), float(splits.get(t, 1.0))])
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2018-01-01")
    ap.add_argument("--end", default="2026-10-30", help="inclusive")
    a = ap.parse_args()
    start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)
    RAW.mkdir(parents=True, exist_ok=True)
    meta = {"downloaded_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "requested_start": a.start, "requested_end": a.end,
            "python": platform.python_version(), "platform": platform.platform(), "assets": {}}

    for asset, sym in CRYPTO.items():
        print(f"[{asset}] Binance {sym} ...")
        kl, host = fetch_binance(sym, start, end)
        rows = [r for r in binance_to_rows(kl) if start <= r[0] <= end]
        fn = f"{asset}_binance_{sym}_1d.csv"
        h = write_csv(rows, RAW / fn, RAW_CR_HEADER, float_decimals=8)
        meta["assets"][asset] = {"file": fn, "source": f"Binance spot klines {sym} 1d (UTC candles)",
                                 "endpoint": f"{host}/api/v3/klines", "quote_currency": "USDT",
                                 "rows": len(rows), "sha256": h}
        print(f"   {len(rows)} rows  {rows[0][0]} .. {rows[-1][0]}  sha256={h[:16]}…")

    for asset, tk in EQUITY.items():
        print(f"[{asset}] Yahoo {tk} ...")
        try:
            rows, how = fetch_yahoo_yfinance(tk, start, end), "yfinance"
            import yfinance  # type: ignore
            how += f" {yfinance.__version__}"
        except Exception as e:  # noqa: BLE001
            print(f"   yfinance failed ({e}); falling back to Yahoo chart API")
            rows, how = fetch_yahoo_chart(tk, start, end), "yahoo v8 chart API"
        rows = [r for r in rows if start <= r[0] <= end]
        fn = f"{asset}_yahoo_1d.csv"
        h = write_csv(rows, RAW / fn, RAW_EQ_HEADER, float_decimals=8)
        meta["assets"][asset] = {"file": fn, "source": f"Yahoo Finance {tk} daily via {how}",
                                 "quote_currency": "USD", "rows": len(rows), "sha256": h}
        print(f"   {len(rows)} rows  {rows[0][0]} .. {rows[-1][0]}  sha256={h[:16]}…")

    write_canonical_json(meta, RAW / "download_meta.json")
    print("\nDone. Next:  python3 data/clean_align.py && python3 data/make_manifest.py")


if __name__ == "__main__":
    main()
