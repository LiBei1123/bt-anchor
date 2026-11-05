"""bt_evidence — reference implementation of docs/EVIDENCE_PACK_SPEC.md.

Standard library only (pandas is optional, used by write_csv when given a DataFrame).
Every team member imports THIS file instead of re-implementing hashing, so that
the bytes we hash are always produced the same way.

    from evidence.bt_evidence import (
        sha256_file, write_canonical_json, write_csv, build_pack, run_id_from_label)
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
from typing import Iterable, Sequence

SPEC_VERSION = "1.0"
PACK_FILE = "pack.json"          # the index file; never a leaf itself
LEAF_PREFIX = b"\x00"
NODE_PREFIX = b"\x01"
SEP = b"\x00"


# ---------------------------------------------------------------- hashing
def sha256_bytes(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def sha256_file(path: str | os.PathLike) -> str:
    """Hex SHA-256 of a file's raw bytes (streamed)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_id_from_label(label: str) -> str:
    """runId (bytes32, 0x-hex) = SHA-256(UTF-8 run label)."""
    validate_run_label(label)
    return "0x" + hashlib.sha256(label.encode("utf-8")).hexdigest()


def validate_run_label(label: str) -> None:
    import re
    if not re.fullmatch(r"[a-z0-9_]+__\d{8}T\d{6}Z__\d{4}", label):
        raise ValueError(
            "run label must look like '<strategy_id>__<YYYYMMDDTHHMMSSZ>__<seq4>', "
            f"e.g. 'ma_cross__20261110T120000Z__0001'; got {label!r}")


# ---------------------------------------------------------- canonical JSON
def _check_numbers(obj, path="$"):
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"non-finite float at {path}: use null or a string instead")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise ValueError(f"non-string key at {path}")
            _check_numbers(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            _check_numbers(v, f"{path}[{i}]")


def _round_floats(obj, ndigits: int):
    if isinstance(obj, float):
        r = round(obj, ndigits)
        return 0.0 if r == 0 else r          # no "-0.0"
    if isinstance(obj, dict):
        return {k: _round_floats(v, ndigits) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round_floats(v, ndigits) for v in obj]
    return obj


def canonical_json_bytes(obj, float_ndigits: int = 10) -> bytes:
    """Spec §3: sorted keys, no spaces, UTF-8, floats rounded to 10 dp,
    no NaN/Inf, single trailing newline."""
    _check_numbers(obj)
    obj = _round_floats(obj, float_ndigits)
    s = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False, allow_nan=False)
    return (s + "\n").encode("utf-8")


def write_canonical_json(obj, path: str | os.PathLike) -> str:
    b = canonical_json_bytes(obj)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b)
    return sha256_bytes(b).hex()


# ------------------------------------------------------------ canonical CSV
def _fmt(v, float_decimals: int) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return ""
        if not math.isfinite(v):
            raise ValueError("inf in CSV")
        s = f"{v:.{float_decimals}f}"
        return "0." + "0" * float_decimals if s.startswith("-") and float(s) == 0 else s
    try:                                   # numpy scalars
        import numpy as np
        if isinstance(v, np.integer):
            return str(int(v))
        if isinstance(v, np.floating):
            return _fmt(float(v), float_decimals)
        if isinstance(v, np.bool_):
            return "true" if bool(v) else "false"
    except ImportError:
        pass
    if hasattr(v, "strftime"):             # date / Timestamp
        return v.strftime("%Y-%m-%d") if getattr(v, "hour", 0) == 0 and getattr(v, "minute", 0) == 0 \
            else v.strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v)


def csv_bytes(rows: Iterable[Sequence], header: Sequence[str], float_decimals: int = 8) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    w.writerow(header)
    for r in rows:
        w.writerow([_fmt(v, float_decimals) for v in r])
    return buf.getvalue().encode("utf-8")


def write_csv(data, path: str | os.PathLike, header: Sequence[str] | None = None,
              float_decimals: int = 8) -> str:
    """Spec §4: UTF-8, LF, header row, comma, floats with fixed decimals (default 8),
    dates YYYY-MM-DD, booleans true/false, missing = empty. Accepts a pandas
    DataFrame (index is NOT written — reset_index() first if you need it) or
    an iterable of rows plus `header`. Returns hex SHA-256 of the bytes written."""
    try:
        import pandas as pd
        if isinstance(data, pd.DataFrame):
            header = [str(c) for c in data.columns]
            rows = data.itertuples(index=False, name=None)
            b = csv_bytes(rows, header, float_decimals)
        else:
            raise TypeError
    except (ImportError, TypeError):
        if header is None:
            raise ValueError("header required when data is not a DataFrame")
        b = csv_bytes(data, header, float_decimals)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(b)
    return sha256_bytes(b).hex()


# ------------------------------------------------------------------ Merkle
def validate_leaf_name(name: str) -> None:
    if not name or "\x00" in name or "\\" in name or name.startswith("/") or ".." in name.split("/"):
        raise ValueError(f"bad leaf name {name!r}")
    if not all(32 <= ord(c) < 127 for c in name):
        raise ValueError(f"leaf name must be printable ASCII: {name!r}")


def leaf_hash(name: str, file_sha256_hex: str) -> bytes:
    """leaf = SHA256(0x00 || name || 0x00 || fileHash[32 bytes])"""
    validate_leaf_name(name)
    return sha256_bytes(LEAF_PREFIX + name.encode("ascii") + SEP + bytes.fromhex(_strip0x(file_sha256_hex)))


def node_hash(left: bytes, right: bytes) -> bytes:
    """node = SHA256(0x01 || left || right)"""
    return sha256_bytes(NODE_PREFIX + left + right)


def _strip0x(h: str) -> str:
    h = h[2:] if h.startswith("0x") else h
    if len(h) != 64:
        raise ValueError("expected 32-byte hex")
    return h


def merkle_levels(leaves: list[bytes]) -> list[list[bytes]]:
    if not leaves:
        raise ValueError("empty tree")
    levels = [leaves]
    while len(levels[-1]) > 1:
        cur, nxt = levels[-1], []
        for i in range(0, len(cur), 2):
            if i + 1 < len(cur):
                nxt.append(node_hash(cur[i], cur[i + 1]))
            else:
                nxt.append(cur[i])            # odd node is promoted, NOT duplicated
        levels.append(nxt)
    return levels


def merkle_root(entries: list[tuple[str, str]]) -> str:
    """entries: [(name, fileSha256Hex)], any order -> sorted by name. Returns 0x-hex root."""
    entries = sorted(entries)
    _check_unique(entries)
    return "0x" + merkle_levels([leaf_hash(n, h) for n, h in entries])[-1][0].hex()


def merkle_proof(entries: list[tuple[str, str]], name: str) -> list[tuple[str, bool]]:
    """Proof for one leaf: list of (siblingHex, siblingIsRight)."""
    entries = sorted(entries)
    _check_unique(entries)
    idx = [n for n, _ in entries].index(name)
    levels = merkle_levels([leaf_hash(n, h) for n, h in entries])
    proof = []
    for level in levels[:-1]:
        sib = idx ^ 1
        if sib < len(level):
            proof.append(("0x" + level[sib].hex(), sib > idx))
        idx //= 2
    return proof


def verify_proof(root_hex: str, name: str, file_sha256_hex: str, proof: list[tuple[str, bool]]) -> bool:
    h = leaf_hash(name, file_sha256_hex)
    for sib_hex, is_right in proof:
        sib = bytes.fromhex(_strip0x(sib_hex))
        h = node_hash(h, sib) if is_right else node_hash(sib, h)
    return "0x" + h.hex() == root_hex.lower()


def _check_unique(entries):
    names = [n for n, _ in entries]
    if len(names) != len(set(names)):
        raise ValueError("duplicate leaf names")


# ------------------------------------------------------------- pack build
REQUIRED_FILES = ["run.json", "params.json", "data_manifest.json", "code_manifest.json",
                  "trades.csv", "equity.csv", "metrics.json"]


def list_pack_files(pack_dir: str | os.PathLike) -> list[str]:
    root = Path(pack_dir)
    out = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            if rel == PACK_FILE or rel.startswith(".") or "/." in rel or rel.endswith(".DS_Store"):
                continue
            out.append(rel)
    return out


def build_pack(pack_dir: str | os.PathLike, strict: bool = True) -> dict:
    """Hash every file in pack_dir (except pack.json), build the Merkle tree,
    write pack.json, return its content."""
    pack_dir = Path(pack_dir)
    files = list_pack_files(pack_dir)
    if strict:
        missing = [f for f in REQUIRED_FILES if f not in files]
        if missing:
            raise FileNotFoundError(f"evidence pack missing required files: {missing}")
    run = json.loads((pack_dir / "run.json").read_text("utf-8"))
    label = run["run_label"]
    leaves = [{"name": f, "sha256": sha256_file(pack_dir / f),
               "bytes": (pack_dir / f).stat().st_size} for f in files]
    root = merkle_root([(l["name"], l["sha256"]) for l in leaves])
    pack = {"spec_version": SPEC_VERSION, "run_label": label,
            "run_id": run_id_from_label(label), "merkle_root": root,
            "hash_algorithm": "sha256", "leaves": leaves}
    write_canonical_json(pack, pack_dir / PACK_FILE)
    return pack


def check_pack(pack_dir: str | os.PathLike) -> tuple[bool, list[str]]:
    """Recompute everything from the files and compare to pack.json.
    Returns (ok, problems). Does NOT talk to the chain (verify.py does that)."""
    pack_dir = Path(pack_dir)
    problems = []
    pack = json.loads((pack_dir / PACK_FILE).read_text("utf-8"))
    listed = {l["name"]: l["sha256"] for l in pack["leaves"]}
    present = set(list_pack_files(pack_dir))
    for extra in sorted(present - set(listed)):
        problems.append(f"file not in pack.json: {extra}")
    for name, h in sorted(listed.items()):
        if name not in present:
            problems.append(f"missing file: {name}")
        elif sha256_file(pack_dir / name) != h:
            problems.append(f"hash mismatch: {name}")
    actual_root = merkle_root([(n, sha256_file(pack_dir / n)) for n in sorted(present)]) if present else None
    if actual_root != pack["merkle_root"]:
        problems.append(f"merkle root mismatch: files give {actual_root}, pack.json says {pack['merkle_root']}")
    run = json.loads((pack_dir / "run.json").read_text("utf-8"))
    if run_id_from_label(run["run_label"]) != pack["run_id"]:
        problems.append("run_id does not match run_label")
    return (not problems, problems)


# ------------------------------------------------- helpers for the engine
def make_run_label(strategy_id: str, seq: int, when=None) -> str:
    """'<strategy_id>__<YYYYMMDDTHHMMSSZ>__<seq4>' (UTC). strategy_id: [a-z0-9_]+"""
    from datetime import datetime, timezone
    when = when or datetime.now(timezone.utc)
    label = f"{strategy_id}__{when.strftime('%Y%m%dT%H%M%SZ')}__{seq:04d}"
    validate_run_label(label)
    return label


def git_commit(repo_root: str | os.PathLike = ".") -> str | None:
    import subprocess
    try:
        out = subprocess.run(["git", "-C", str(repo_root), "rev-parse", "HEAD"],
                             capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(repo_root), "status", "--porcelain"],
                               capture_output=True, text=True, check=True).stdout.strip()
        return out + ("-dirty" if dirty else "")
    except Exception:  # noqa: BLE001
        return None


def write_code_manifest(pack_dir: str | os.PathLike, code_files: Iterable[str | os.PathLike],
                        repo_root: str | os.PathLike = ".") -> str:
    """Hash the source files that produced this run (engine + strategy + config)."""
    repo_root = Path(repo_root).resolve()
    files = []
    for f in sorted({Path(p).resolve() for p in code_files}):
        files.append({"path": f.relative_to(repo_root).as_posix(), "sha256": sha256_file(f)})
    import platform
    return write_canonical_json({"git_commit": git_commit(repo_root), "python": platform.python_version(),
                                 "files": files}, Path(pack_dir) / "code_manifest.json")
