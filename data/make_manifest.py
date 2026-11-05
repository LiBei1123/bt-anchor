"""Step 2 — SHA-256 every data file and write data/manifest.json (the data snapshot ID).

    python3 data/make_manifest.py           # write manifest
    python3 data/make_manifest.py --check   # verify files still match manifest

data/manifest.json is what goes into every evidence pack as data_manifest.json.
`snapshot_root` (Merkle root over all data files, same rules as the evidence
pack) is the single "dataHash" that identifies this exact data snapshot.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evidence.bt_evidence import merkle_root, sha256_file, write_canonical_json  # noqa: E402

DATA = ROOT / "data"
MANIFEST = DATA / "manifest.json"
DIRS = ["raw", "processed"]


def describe_csv(p: Path) -> dict:
    with open(p, newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        header = next(r)
        dates, n = [], 0
        for row in r:
            n += 1
            if header and header[0] == "date":
                dates.append(row[0])
    d = {"rows": n, "columns": header}
    if dates:
        d["date_min"], d["date_max"] = min(dates), max(dates)
    return d


def collect() -> list[dict]:
    files = []
    for sub in DIRS:
        for p in sorted((DATA / sub).glob("*")):
            if p.is_file() and not p.name.startswith("."):
                e = {"path": f"{sub}/{p.name}", "sha256": sha256_file(p), "bytes": p.stat().st_size}
                if p.suffix == ".csv":
                    e.update(describe_csv(p))
                files.append(e)
    if not files:
        raise SystemExit("no data files found — run download_data.py and clean_align.py first")
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = collect()
    root = merkle_root([(f["path"], f["sha256"]) for f in files])
    if a.check:
        import json
        m = json.loads(MANIFEST.read_text("utf-8"))
        old = {f["path"]: f["sha256"] for f in m["files"]}
        new = {f["path"]: f["sha256"] for f in files}
        bad = sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))
        for p in bad:
            print(f"  CHANGED/MISSING: {p}")
        ok = not bad and root == m["snapshot_root"]
        print(("OK  " if ok else "FAIL") + f" snapshot_root {m['snapshot_root']}")
        sys.exit(0 if ok else 1)
    manifest = {
        "spec_version": "1.0",
        "snapshot_root": root,
        "hash_algorithm": "sha256",
        "merkle_rules": "docs/EVIDENCE_PACK_SPEC.md section 5 (leaf name = path below data/)",
        "main_file": "processed/prices_aligned_long.csv",
        "files": files,
    }
    write_canonical_json(manifest, MANIFEST)
    for f in files:
        print(f"{f['sha256']}  {f['path']}  ({f.get('rows', '-')} rows)")
    print(f"\nsnapshot_root = {root}\nwrote {MANIFEST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
