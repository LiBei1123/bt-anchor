"""Create a FAKE evidence pack (random prices, dummy strategy) to test the
pipeline end to end before Huang's real results exist.

    python3 evidence/make_fake_pack.py            # -> runs/demo_fake__20261105T000000Z__0001/
"""
import random, sys
from datetime import date, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evidence.bt_evidence import build_pack, sha256_file, write_canonical_json, write_csv  # noqa: E402

LABEL = sys.argv[1] if len(sys.argv) > 1 else "demo_fake__20261105T000000Z__0001"
d = ROOT / "runs" / LABEL
rng = random.Random(42)

days = [date(2025, 1, 1) + timedelta(i) for i in range(60) if (date(2025, 1, 1) + timedelta(i)).weekday() < 5]
nav, eq, trades = 1.0, [], []
for i, day in enumerate(days):
    r = rng.gauss(0.0005, 0.01); nav *= 1 + r
    eq.append([day, round(nav, 10), r])
    if i % 10 == 0:
        trades.append([day, "BTC", "BUY" if i % 20 == 0 else "SELL", 0.1, 50000 + 100 * i, 0.001 * 5000])

write_canonical_json({"spec_version": "1.0", "run_label": LABEL, "strategy_id": "demo_fake",
                      "description": "FAKE run for pipeline testing only — not a real back-test",
                      "engine": {"name": "fake", "version": "0"}, "seed": 42,
                      "sample": {"start": str(days[0]), "end": str(days[-1]), "split": "in_sample"},
                      "created_utc": "2026-11-05T00:00:00Z"}, d / "run.json")
write_canonical_json({"fast": 10, "slow": 50, "fee_bps": 10, "slippage_bps": 5, "fill": "next_open"}, d / "params.json")
dm = ROOT / "data" / "manifest.json"
if dm.exists():
    (d / "data_manifest.json").write_bytes(dm.read_bytes())
else:
    write_canonical_json({"note": "FAKE — no real data manifest yet", "snapshot_root": "0x" + "00" * 32}, d / "data_manifest.json")
write_canonical_json({"git_commit": "0" * 40, "files": [{"path": "evidence/make_fake_pack.py",
                      "sha256": sha256_file(__file__)}]}, d / "code_manifest.json")
write_csv(trades, d / "trades.csv", ["date", "asset", "side", "qty", "price", "fee"])
write_csv(eq, d / "equity.csv", ["date", "nav", "ret"], float_decimals=10)
write_canonical_json({"total_return": nav - 1, "n_days": len(days), "n_trades": len(trades)}, d / "metrics.json")
p = build_pack(d)
print(f"fake pack -> {d.relative_to(ROOT)}\nrun_id      {p['run_id']}\nmerkle_root {p['merkle_root']}")
