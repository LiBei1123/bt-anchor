"""python3 -m pytest tests_py -q"""
import json, shutil, subprocess, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from evidence.bt_evidence import (canonical_json_bytes, merkle_root, merkle_proof, verify_proof,
                                  check_pack, build_pack, run_id_from_label, leaf_hash)

H = lambda s: __import__("hashlib").sha256(s.encode()).hexdigest()

def test_canonical_json_is_order_and_whitespace_independent():
    assert canonical_json_bytes({"b": 1, "a": [1.0, 2]}) == canonical_json_bytes({"a": [1.0, 2], "b": 1})
    assert canonical_json_bytes({"x": 0.1 + 0.2}) == b'{"x":0.3}\n'
    assert canonical_json_bytes({"x": -0.0}) == b'{"x":0.0}\n'

def test_canonical_json_rejects_nan():
    with pytest.raises(ValueError):
        canonical_json_bytes({"x": float("nan")})

def test_root_independent_of_input_order_and_proofs_verify():
    e = [(f"f{i}.csv", H(str(i))) for i in range(5)]
    assert merkle_root(e) == merkle_root(list(reversed(e)))
    r = merkle_root(e)
    for n, h in e:
        assert verify_proof(r, n, h, merkle_proof(e, n))
        assert not verify_proof(r, n, H("x"), merkle_proof(e, n))

def test_odd_node_is_promoted_not_duplicated():
    # Bitcoin-style duplication would make [a,b,c] and [a,b,c,c] collide; ours must not.
    e3 = [("a", H("a")), ("b", H("b")), ("c", H("c"))]
    assert merkle_root(e3) != merkle_root(e3 + [("c2", H("c"))])

def test_leaf_name_is_bound():
    assert leaf_hash("trades.csv", H("x")) != leaf_hash("equity.csv", H("x"))

def test_run_label_format():
    assert run_id_from_label("ma_cross__20261110T120000Z__0001").startswith("0x")
    with pytest.raises(ValueError):
        run_id_from_label("MA cross run 1")

@pytest.fixture
def pack(tmp_path):
    subprocess.run([sys.executable, str(ROOT / "evidence" / "make_fake_pack.py"), "t__20260101T000000Z__0001"], check=True,
                   capture_output=True)
    src = ROOT / "runs" / "t__20260101T000000Z__0001"
    dst = tmp_path / "p"; shutil.copytree(src, dst); shutil.rmtree(src)
    return dst

def test_untouched_pack_passes(pack):
    assert check_pack(pack) == (True, [])

@pytest.mark.parametrize("fname,mutate", [
    ("equity.csv", lambda b: b.replace(b"0.", b"1.", 1)),     # change one number
    ("params.json", lambda b: b.replace(b'"fast":10', b'"fast":11')),
    ("trades.csv", lambda b: b + b"2025-03-01,BTC,BUY,1,1,0\n"),
])
def test_any_tamper_is_detected(pack, fname, mutate):
    p = pack / fname; p.write_bytes(mutate(p.read_bytes()))
    ok, probs = check_pack(pack)
    assert not ok and any(fname in x for x in probs)

def test_added_or_deleted_file_is_detected(pack):
    (pack / "extra.txt").write_text("hi")
    assert not check_pack(pack)[0]
    (pack / "extra.txt").unlink(); (pack / "metrics.json").unlink()
    assert not check_pack(pack)[0]
