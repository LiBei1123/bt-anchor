"""Step 7 — independently verify an anchored evidence pack (EVIDENCE_PACK_SPEC.md §8).

    python3 verify.py runs/<label>                 # steps 1-5 (reads Sepolia)
    python3 verify.py runs/<label> --rerun         # + step 6: check code commit and re-run the back-test
    python3 verify.py --all [--rerun]              # every pack that has an anchors/<label>.json receipt
    python3 verify.py runs/<label> --offline       # skip the chain read (steps 1-3, 5[, 6] only)

Chain access: pure Python standard library (JSON-RPC eth_call), no wallet, no private key.
RPC URL: --rpc, else env SEPOLIA_RPC_URL, else a public Sepolia node.

What a PASS means (spec §9): the files are byte-identical to what TEAM_ADDRESS anchored at
the printed block time, and they were produced from the official data snapshot (and, with
--rerun, from the recorded code). It does NOT mean the prices are true or the strategy is good.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from evidence.bt_evidence import (check_pack, merkle_root, run_id_from_label,  # noqa: E402
                                  sha256_file, canonical_json_bytes)

# ---------------------------------------------------------------- public constants
CHAIN_ID = 11155111                                                   # Sepolia
TEAM_ADDRESS = "0xab4b27786a22FB5976989bDF37854e449D308fA6"           # the only submitter we trust
OFFICIAL_SNAPSHOT_ROOT = "0x11ef5a74cafabd5f5481479c2b283adddbf581f607791cbeee53b590eec96552"
DEFAULT_RPC = "https://ethereum-sepolia-rpc.publicnode.com"
SEL_GET_RECORD = "3aef11b1"     # getRecord(address,bytes32)  (from solc methodIdentifiers)
SEL_ANCHOR_COUNT = "368392d5"   # anchorCount(address)


def contract_address() -> str:
    if os.environ.get("ANCHOR_ADDRESS"):
        return os.environ["ANCHOR_ADDRESS"]
    f = ROOT / f"ignition/deployments/chain-{CHAIN_ID}/deployed_addresses.json"
    return json.loads(f.read_text())["BacktestAnchorModule#BacktestAnchor"]


# ---------------------------------------------------------------- minimal JSON-RPC
def _word(hex_no0x: str) -> str:
    return hex_no0x.lower().rjust(64, "0")


def eth_call(rpc: str, to: str, data_hex: str) -> bytes:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_call",
                       "params": [{"to": to, "data": "0x" + data_hex}, "latest"]}).encode()
    req = urllib.request.Request(rpc, data=body, headers={"content-type": "application/json",
                                                          "user-agent": "bt-anchor-verify"})
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read())
    if "error" in resp:
        raise RuntimeError(f"RPC error: {resp['error']}")
    return bytes.fromhex(resp["result"][2:])


def chain_id(rpc: str) -> int:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_chainId", "params": []}).encode()
    req = urllib.request.Request(rpc, data=body, headers={"content-type": "application/json",
                                                          "user-agent": "bt-anchor-verify"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return int(json.loads(r.read())["result"], 16)


def get_record(rpc: str, contract: str, submitter: str, run_id: str):
    out = eth_call(rpc, contract, SEL_GET_RECORD + _word(submitter[2:]) + _word(run_id[2:]))
    if len(out) < 128:
        raise RuntimeError(f"unexpected getRecord return ({len(out)} bytes) — wrong contract address?")
    w = [out[i:i + 32] for i in range(0, 128, 32)]
    return "0x" + w[0].hex(), int.from_bytes(w[1], "big"), int.from_bytes(w[2], "big"), int.from_bytes(w[3], "big")


def anchor_count(rpc: str, contract: str, submitter: str) -> int:
    return int.from_bytes(eth_call(rpc, contract, SEL_ANCHOR_COUNT + _word(submitter[2:]))[:32], "big")


# ---------------------------------------------------------------- report helpers
class Report:
    def __init__(self, label: str):
        self.label, self.ok, self.lines = label, True, []

    def step(self, n, title, passed, detail=""):
        mark = {True: "PASS", False: "FAIL", None: "SKIP"}[passed]
        if passed is False:
            self.ok = False
        self.lines.append(f"  [{mark}] {n}. {title}" + (f"\n         {detail}" if detail else ""))

    def print(self):
        print(f"\n== {self.label}")
        print("\n".join(self.lines))
        print(f"  => {'VERIFIED' if self.ok else 'NOT VERIFIED'}")


def git_blob_sha256(commit: str, path: str) -> str | None:
    try:
        b = subprocess.run(["git", "-C", str(ROOT), "show", f"{commit}:{path}"],
                           capture_output=True, check=True).stdout
        return hashlib.sha256(b).hexdigest()
    except subprocess.CalledProcessError:
        return None


# ---------------------------------------------------------------- the 6 steps
def verify(pack_dir: Path, rpc: str | None, rerun: bool) -> bool:
    pack = json.loads((pack_dir / "pack.json").read_text("utf-8"))
    run = json.loads((pack_dir / "run.json").read_text("utf-8"))
    label = run["run_label"]
    rep = Report(label)

    # 1. every file hash vs pack.json, no extra / missing files
    ok, problems = check_pack(pack_dir)
    file_problems = [p for p in problems if not p.startswith(("merkle root", "run_id"))]
    rep.step(1, f"file hashes ({len(pack['leaves'])} files) match pack.json", not file_problems,
             "; ".join(file_problems))

    # 2. Merkle root recomputed from the files themselves (not from pack.json)
    names = sorted(p.name for p in pack_dir.iterdir() if p.is_file() and p.name != "pack.json"
                   and not p.name.startswith("."))
    root = merkle_root([(n, sha256_file(pack_dir / n)) for n in names])
    rep.step(2, "Merkle root recomputed from files", root == pack["merkle_root"],
             f"root {root}" if root == pack["merkle_root"] else f"files {root} != pack.json {pack['merkle_root']}")

    # 3. runId = SHA-256(run_label)
    rid = run_id_from_label(label)
    rep.step(3, "runId = SHA-256(run_label)", rid == pack["run_id"] and label == pack["run_label"], f"runId {rid}")

    # 4. on-chain record of TEAM_ADDRESS
    if rpc is None:
        rep.step(4, "on-chain record", None, "--offline: chain not checked, this pack is NOT verified against the chain")
    else:
        try:
            contract = contract_address()
            cid = chain_id(rpc)
            if cid != CHAIN_ID:
                raise RuntimeError(f"RPC is chain {cid}, expected Sepolia {CHAIN_ID}")
            onroot, ts, bn, idx = get_record(rpc, contract, TEAM_ADDRESS, rid)
            if ts == 0:
                rep.step(4, "on-chain record", False, f"no record for {TEAM_ADDRESS} / {rid} in {contract}")
            else:
                when = datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                rep.step(4, "on-chain root == recomputed root", onroot.lower() == root.lower(),
                         f"contract {contract}, submitter {TEAM_ADDRESS}\n"
                         f"         block {bn}, time {when}, index #{idx}"
                         + ("" if onroot.lower() == root.lower() else f"\n         chain root {onroot}"))
        except Exception as e:  # noqa: BLE001
            rep.step(4, "on-chain record", False, f"could not read chain: {e}")

    # 5. data snapshot is the official frozen one
    dm = json.loads((pack_dir / "data_manifest.json").read_text("utf-8"))
    snap_ok = dm.get("snapshot_root") == OFFICIAL_SNAPSHOT_ROOT
    recomputed = merkle_root([(f["path"], f["sha256"]) for f in dm["files"]]) if dm.get("files") else None
    rep.step(5, "data snapshot = official frozen snapshot", snap_ok and recomputed == OFFICIAL_SNAPSHOT_ROOT,
             f"snapshot_root {dm.get('snapshot_root')}")

    # 6. (optional) code at recorded commit + deterministic re-run
    if not rerun:
        rep.step(6, "code + re-run", None, "use --rerun to check")
    else:
        cm = json.loads((pack_dir / "code_manifest.json").read_text("utf-8"))
        commit = cm.get("git_commit") or ""
        bad = []
        if commit.endswith("-dirty") or not commit:
            bad.append(f"commit '{commit}' is dirty/missing")
        else:
            for f in cm["files"]:
                h = git_blob_sha256(commit, f["path"])
                if h != f["sha256"]:
                    bad.append(f"{f['path']} @ {commit[:7]}: " + ("not in git" if h is None else "hash differs"))
        rep.step("6a", f"code files match git commit {commit[:7]}", not bad, "; ".join(bad))
        try:
            rep.step("6b", "re-run back-test reproduces trades/equity/metrics byte-for-byte",
                     *rerun_backtest(pack_dir, run))
        except Exception as e:  # noqa: BLE001
            rep.step("6b", "re-run back-test", False, f"{type(e).__name__}: {e}")

    rep.print()
    return rep.ok


def rerun_backtest(pack_dir: Path, run: dict):
    """Re-run with the CURRENT working-tree engine. 6a tells you whether that equals the recorded code."""
    import pandas as pd
    from huang.experiment import backtest
    from evidence.bt_evidence import write_csv
    p = json.loads((pack_dir / "params.json").read_text("utf-8"))
    frame = pd.read_csv(ROOT / "data/processed/prices_aligned_long.csv")
    frame = frame[frame.asset == p["asset"]].reset_index(drop=True)
    e, t, m = backtest(frame, p["strategy"], p["parameters"], run["sample"]["start"], run["sample"]["end"],
                       fee_bps=p["fee_bps"], slippage_bps=p["slippage_bps"])
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        write_csv(e, tmp / "equity.csv", float_decimals=10)
        write_csv(t, tmp / "trades.csv", header=["date", "asset", "side", "qty", "price", "fee", "signal_date"])
        (tmp / "metrics.json").write_bytes(canonical_json_bytes(m))
        diff = [n for n in ("trades.csv", "equity.csv", "metrics.json")
                if sha256_file(tmp / n) != sha256_file(pack_dir / n)]
    return (not diff, "differs: " + ", ".join(diff) if diff else "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("packs", nargs="*", help="runs/<label> directories")
    ap.add_argument("--all", action="store_true", help="every pack with an anchors/<label>.json receipt")
    ap.add_argument("--rerun", action="store_true", help="step 6: check code commit and re-run the back-test")
    ap.add_argument("--offline", action="store_true", help="skip the chain read")
    ap.add_argument("--rpc", default=os.environ.get("SEPOLIA_RPC_URL", DEFAULT_RPC))
    a = ap.parse_args()

    packs = [Path(p) for p in a.packs]
    if a.all:
        packs += [ROOT / "runs" / f.stem for f in sorted((ROOT / "anchors").glob("*.json"))
                  if (ROOT / "runs" / f.stem / "pack.json").exists() and not f.stem.startswith("demo_")]
    if not packs:
        ap.error("give runs/<label> or --all")
    os.chdir(ROOT)
    results = [verify(p, None if a.offline else a.rpc, a.rerun) for p in packs]
    n_ok = sum(results)
    print(f"\n{n_ok}/{len(results)} verified" + (" (offline: chain NOT checked)" if a.offline else ""))
    if not a.offline:
        try:
            print(f"anchorCount({TEAM_ADDRESS}) on-chain = {anchor_count(a.rpc, contract_address(), TEAM_ADDRESS)}")
        except Exception as e:  # noqa: BLE001
            print(f"anchorCount: could not read ({e})")
    sys.exit(0 if n_ok == len(results) else 1)


if __name__ == "__main__":
    main()
