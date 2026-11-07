"""Step 8 — gas / cost summary of every on-chain anchor.

    python3 scripts/gas_report.py                       # -> docs/GAS_REPORT.md + anchors/summary.csv
    python3 scripts/gas_report.py --gwei 2 --eth-usd 3000   # add a hypothetical mainnet cost column

Reads only anchors/*.json (receipts written by scripts/anchor.ts) and runs/<label>/pack.json.
The "store everything on-chain" column is a LOWER BOUND: classic 20,000 gas per new 32-byte
storage slot (EIP-2200). Sepolia after EIP-8037 charges more for new storage, so the real
ratio would be even larger.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SSTORE_NEW = 20_000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gwei", type=float, help="hypothetical mainnet gas price (gwei)")
    ap.add_argument("--eth-usd", type=float, help="hypothetical ETH price in USD")
    a = ap.parse_args()

    rows = []
    for f in sorted((ROOT / "anchors").glob("*.json")):
        r = json.loads(f.read_text())
        pack = ROOT / "runs" / r["run_label"] / "pack.json"
        nbytes = sum(l["bytes"] for l in json.loads(pack.read_text())["leaves"]) if pack.exists() else None
        rows.append(dict(run_label=r["run_label"], index=r["index"], block=r["block_number"],
                         gas_used=int(r["gas_used"]), gas_price_wei=int(r["effective_gas_price_wei"]),
                         fee_wei=int(r["fee_wei"]), pack_bytes=nbytes,
                         onchain_storage_gas_lower_bound=(math.ceil(nbytes / 32) * SSTORE_NEW if nbytes else None),
                         tx=r["explorer_tx"]))
    rows.sort(key=lambda x: x["index"])

    with open(ROOT / "anchors" / "summary.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader(); w.writerows(rows)

    formal = [r for r in rows if not r["run_label"].startswith("demo_")]
    first = rows[0]
    g = [r["gas_used"] for r in formal]
    fee = sum(r["fee_wei"] for r in formal) / 1e18
    full = [r["onchain_storage_gas_lower_bound"] for r in formal if r["onchain_storage_gas_lower_bound"]]
    pb = [r["pack_bytes"] for r in formal if r["pack_bytes"]]

    md = ["# Gas 与成本报告（第 8 步）", "",
          "由 `scripts/gas_report.py` 根据 `anchors/*.json` 自动生成，不要手改。逐笔明细见 `anchors/summary.csv`。", "",
          "网络：Sepolia（chain 11155111），合约 `0xFF49136AD55F17a57A594FCa964E18E941978c59`。", "",
          "| 项目 | 数值 |", "|---|---|",
          f"| 首笔锚定（{first['run_label']}，index #{first['index']}） | {first['gas_used']:,} gas |",
          f"| 正式锚定笔数 | {len(formal)} |",
          f"| 正式锚定每笔 gas（最小 / 中位数 / 最大） | {min(g):,} / {int(statistics.median(g)):,} / {max(g):,} |",
          f"| 正式锚定合计 | {sum(g):,} gas ≈ {fee:.6f} Sepolia ETH |",
          f"| 每个证据包平均大小 | {statistics.mean(pb)/1024:.1f} KB（{min(pb):,}–{max(pb):,} bytes） |",
          f"| 若把整包写进合约存储（下限，20k gas/32 字节） | 平均约 {int(statistics.mean(full)):,} gas/包，"
          f"是锚定 root 的约 {statistics.mean(full)/statistics.median(g):,.0f} 倍 |", ""]
    if a.gwei and a.eth_usd:
        usd = statistics.median(g) * a.gwei * 1e-9 * a.eth_usd
        md += [f"假设主网 gas 价格 {a.gwei} gwei、ETH = ${a.eth_usd:,.0f}：每次锚定约 **${usd:.3f}**"
               f"（{statistics.median(g):,} gas × {a.gwei} gwei）。这只是假设参数下的估算，不是实测。", ""]
    md += ["## 解读", "",
           "- **首笔比之后贵**：第一次锚定要把 `anchorCount` 和 `totalAnchors` 从 0 写成非 0（新存储槽）；"
           "之后只是改已有的槽，只有每个 run 自己的记录是新写入，所以每笔 gas 几乎恒定。",
           "- **成本与回测规模无关**：不论回测文件多大、调参试了多少组，上链的都只是一个 32 字节的 Merkle root，"
           "每包 gas 基本固定。这就是用 Merkle root 而不是上传全部数据的原因。",
           "- **本地链 vs Sepolia**：本地 Hardhat 链（旧 gas 规则）锚定约 114k gas；Sepolia 实测约 264k，"
           "差异应来自 Sepolia 网络升级（EIP-8037）对新存储写入的重新定价（依据交接记录，本报告未独立核实）；报告中以 Sepolia 实测为准并注明网络。",
           "- 测试网 ETH 没有市场价值，任何美元数字都只是代入假设参数的估算。", ""]
    (ROOT / "docs" / "GAS_REPORT.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
