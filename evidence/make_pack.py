"""Build pack.json (Merkle root + runId) for an evidence-pack folder.

    python3 evidence/make_pack.py runs/ma_cross__20261110T120000Z__0001
    python3 evidence/make_pack.py runs/<label> --check      # recompute & compare
    python3 evidence/make_pack.py runs/<label> --proof trades.csv   # proof for one file
"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from evidence.bt_evidence import build_pack, check_pack, merkle_proof, PACK_FILE  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("pack_dir")
ap.add_argument("--check", action="store_true")
ap.add_argument("--proof", metavar="FILE")
a = ap.parse_args()
d = Path(a.pack_dir)
if a.check:
    ok, probs = check_pack(d)
    print("OK" if ok else "FAIL"); [print("  " + p) for p in probs]; sys.exit(0 if ok else 1)
if a.proof:
    pack = json.loads((d / PACK_FILE).read_text("utf-8"))
    entries = [(l["name"], l["sha256"]) for l in pack["leaves"]]
    h = dict(entries)[a.proof]
    pr = merkle_proof(entries, a.proof)
    print(json.dumps({"root": pack["merkle_root"], "name": a.proof, "fileHash": "0x" + h,
                      "proof": [p for p, _ in pr], "isRight": [r for _, r in pr]}, indent=2))
    sys.exit(0)
pack = build_pack(d)
print(f"run_label   {pack['run_label']}\nrun_id      {pack['run_id']}\nmerkle_root {pack['merkle_root']}\nleaves      {len(pack['leaves'])}")
