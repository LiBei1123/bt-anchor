"""Step 7 demo — tamper with copies of an anchored pack and show verify.py catching it.

    python3 scripts/tamper_demo.py                      # default pack, reads Sepolia
    python3 scripts/tamper_demo.py runs/<label>         # any anchored pack
    python3 scripts/tamper_demo.py --offline            # no network (step 4 skipped)

Never touches the real files: every case works on a copy in a temp folder.
Cases: 0 untouched | 1 change data (one price in the data snapshot) | 2 change a parameter
       | 3 change the trade log | 4 inflate the Sharpe ratio | 5 delete a trade
       | 6 inflate Sharpe AND rebuild pack.json — passes all local checks, only the chain catches it
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import verify  # noqa: E402
from evidence.bt_evidence import build_pack, merkle_root, sha256_file  # noqa: E402

DEFAULT = "runs/huang_btc_ma__20261107T130338Z__0002"


def edit_json(path: Path, fn):
    d = json.loads(path.read_text("utf-8")); fn(d)
    path.write_text(json.dumps(d, sort_keys=True, separators=(",", ":")), "utf-8")


def edit_line(path: Path, lineno: int, fn):
    lines = path.read_text("utf-8").split("\n"); lines[lineno] = fn(lines[lineno])
    path.write_text("\n".join(lines), "utf-8")


def bump_price(line: str) -> str:            # date,asset,side,qty,price,... -> price +1%
    c = line.split(","); c[4] = f"{float(c[4]) * 1.01:.8f}"; return ",".join(c)


def drop_worst_trade(d: Path):
    lines = d.joinpath("trades.csv").read_text("utf-8").split("\n")
    sells = [i for i, l in enumerate(lines[1:], 1) if ",SELL," in l]
    del lines[sells[0]]
    d.joinpath("trades.csv").write_text("\n".join(lines), "utf-8")


def data_case():
    """Change one close price in a COPY of the frozen data and recompute the snapshot root."""
    m = json.loads((ROOT / "data/manifest.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        main = ROOT / "data" / m["main_file"]
        cp = Path(tmp) / "prices.csv"; shutil.copyfile(main, cp)
        edit_line(cp, 100, lambda l: l[:-1] + ("1" if l[-1] != "1" else "2"))   # last digit of one row
        h = sha256_file(cp)
    files = [(f["path"], h if f["path"] == m["main_file"] else f["sha256"]) for f in m["files"]]
    root = merkle_root(files)
    ok = root == verify.OFFICIAL_SNAPSHOT_ROOT
    print(f"\n### case 1 — change ONE digit of ONE price in {m['main_file']}")
    print(f"  official snapshot_root {verify.OFFICIAL_SNAPSHOT_ROOT}\n  tampered snapshot_root {root}")
    print(f"  => {'not detected ?!' if ok else 'DETECTED: snapshot root changes, every pack using it fails step 5'}")
    return not ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack", nargs="?", default=DEFAULT)
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--rpc", default=verify.DEFAULT_RPC)
    a = ap.parse_args()
    src = (ROOT / a.pack).resolve()
    rpc = None if a.offline else a.rpc

    cases = [
        ("0 — untouched copy (should PASS)", lambda d: None),
        ("2 — change a parameter: fee_bps 10 -> 0", lambda d: edit_json(d / "params.json", lambda x: x.update(fee_bps=0))),
        ("3 — change the trade log: first trade price +1%", lambda d: edit_line(d / "trades.csv", 1, bump_price)),
        ("4 — inflate the result: Sharpe -> 3.0", lambda d: edit_json(d / "metrics.json", lambda x: x.update(sharpe=3.0))),
        ("5 — hide a trade: delete the first SELL from the log", drop_worst_trade),
        ("6 — clever forger: inflate Sharpe AND rebuild pack.json so local checks pass",
         lambda d: (edit_json(d / "metrics.json", lambda x: x.update(sharpe=3.0)), build_pack(d))),
    ]
    summary = []
    with tempfile.TemporaryDirectory() as tmp:
        for title, mutate in cases:
            d = Path(tmp) / title[0]; shutil.copytree(src, d); mutate(d)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                ok = verify.verify(d, rpc, rerun=False)
            print(f"\n### case {title}")
            fails = [l for l in buf.getvalue().splitlines() if "[FAIL]" in l or "chain root" in l or "=>" in l]
            print("\n".join(fails) if fails else buf.getvalue())
            # case 6 passes every LOCAL check; only the chain (step 4) can catch it
            expected = title.startswith("0") or (title.startswith("6") and rpc is None)
            if title.startswith("6"):
                print("  (offline this case PASSES: only the on-chain root can expose it)" if rpc is None
                      else "  -> local files are self-consistent; the on-chain root is what exposes the forgery")
            summary.append((title, ok == expected))
            if title.startswith("0"):
                summary.append(("1 — change data", data_case()))
    print("\n=== summary")
    for t, good in summary:
        print(f"  {'OK ' if good else 'BAD'}  case {t}")
    sys.exit(0 if all(g for _, g in summary) else 1)


if __name__ == "__main__":
    main()
