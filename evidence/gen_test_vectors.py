"""Generate cross-language Merkle test vectors (Python -> Solidity tests).
Run:  python3 -m evidence.gen_test_vectors   (writes test/fixtures/merkle_vectors.json)"""
import hashlib, json
from pathlib import Path
from evidence.bt_evidence import merkle_root, merkle_proof, verify_proof, canonical_json_bytes

vectors = []
for n in range(1, 8):                      # 1..7 leaves: covers every odd/even shape
    entries = [(f"file_{i}.csv", hashlib.sha256(f"content {n}-{i}".encode()).hexdigest()) for i in range(n)]
    root = merkle_root(entries)
    for name, h in entries:
        proof = merkle_proof(entries, name)
        assert verify_proof(root, name, h, proof)
        vectors.append({"n": n, "root": root, "name": name, "fileHash": "0x" + h,
                        "proof": [p for p, _ in proof], "isRight": [r for _, r in proof]})
out = Path(__file__).resolve().parent.parent / "test" / "fixtures" / "merkle_vectors.json"
out.write_bytes(canonical_json_bytes(vectors))
print(f"wrote {len(vectors)} vectors -> {out}")
