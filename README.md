# bt-anchor：区块链锚定的回测证据

MSBD5017 小组项目（Trade track · Topic 1）中由 Li Bei 负责的部分：数据快照、证据包规范和上链合约。
回测引擎和策略由 Huang 负责，分析与展示由 Xue 负责，交接说明见 `HANDOFF.md`。

```
contracts/BacktestAnchor.sol     上链合约：write-once，无 owner，无后门
test/BacktestAnchor.ts           合约单元测试（10 个）
evidence/bt_evidence.py          哈希、规范化 JSON/CSV、Merkle 的参考实现（全组共用）
evidence/make_pack.py            生成 pack.json / 校验 / 导出单个文件的证明
evidence/make_fake_pack.py       假数据证据包，用于端到端测试
tests_py/                        Python 单元测试（11 个），含篡改检测
data/download_data.py            第 1 步：下载 BTC/ETH/SPY/QQQ 日线（需要联网，只跑一次）
data/clean_align.py              第 1 步：清洗 + 日历对齐 + 质量报告
data/make_manifest.py            第 2 步：SHA-256 数据清单 + snapshot_root
docs/EVIDENCE_PACK_SPEC.md       第 3 步：证据包规范
ignition/modules/                部署模块
scripts/anchor.ts                把一个证据包锚定上链
scripts/demo_local.ts            本地链完整演示（不需要钱包）
```

---

## 0. 第一次安装（Mac 终端，约 3 分钟）

需要 Node ≥ 22 和 Python ≥ 3.10。

```bash
cd bt-anchor
npm install
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
npm test                          # 应显示 10 passing
python3 -m pytest tests_py -q     # 应显示 11 passed
npm run demo                      # 本地链演示：部署 → 锚定 → 读回 → 防覆盖 → 链上 Merkle 证明
```

## 1–2. 数据快照（下载、清洗、对齐、哈希）

```bash
source .venv/bin/activate
python3 data/download_data.py          # 默认 2018-01-01 .. 2026-10-30；需联网
python3 data/clean_align.py            # → data/processed/*.csv + data_quality_report.md
python3 data/make_manifest.py          # → data/manifest.json，最后一行打印 snapshot_root
```

跑完以后：
1. **打开 `data/processed/data_quality_report.md` 逐条看**。被标记的大涨大跌要人工确认是真实行情（例如 2020-03-12 BTC 大跌是真的）。
2. **冻结数据**：之后**不要再下载**。Yahoo 会回溯修订复权价，重新下载出来的哈希会变。把 `data/` 整个提交到 git，或者打包发给组员。
3. 任何人都可以用 `python3 data/make_manifest.py --check` 确认手上的数据和清单一致。

对齐规则、数据来源和已知局限写在 `data/clean_align.py` 顶部和 `HANDOFF.md` 里。

## 4. 合约测试

`npm test`。⚠️ 助教提醒过，AI 写的测试可能为了通过而迁就代码。这些测试是 AI 起草的，**请你逐条读一遍，确认每条断言测的就是你想要的性质**，再自己补 1–2 条。比如：同一区块里连续锚定两个 run，index 应该是 1 和 2。

## 5. 部署到测试网，用假数据跑通一次

**先用一个全新的钱包**，只用来做这个项目，不要用存过真钱的钱包。

```bash
# (a) 用 keystore 存私钥和 RPC 地址（助教 10/3 教的方法，加密保存，不会写进代码）
npx hardhat keystore set DEPLOYER_PRIVATE_KEY
npx hardhat keystore set SEPOLIA_RPC_URL      # 例如 https://ethereum-sepolia-rpc.publicnode.com
#   如果用课程的 ChainLab 测试网：npx hardhat keystore set CHAINLAB_RPC_URL（网址以 Canvas 为准）

# (b) 去 faucet 领测试币（Sepolia faucet，或 ChainLab faucet 每次 0.5）
#     部署约需 53 万 gas，每次锚定约 11 万 gas，领 0.05 ETH 就够

# (c) 部署
npx hardhat ignition deploy ignition/modules/BacktestAnchor.ts --network sepolia
#   → 地址记录在 ignition/deployments/chain-11155111/deployed_addresses.json（要提交到 git）

# (d) 用假数据锚定一次
python3 evidence/make_fake_pack.py
PACK=runs/demo_fake__20261105T000000Z__0001 npx hardhat run scripts/anchor.ts --network sepolia
#   → anchors/demo_fake__....json，里面有 tx hash 和 Etherscan 链接
```

最后把 **合约地址、部署钱包地址（TEAM_ADDRESS）、这笔 tx 的 Etherscan 链接** 发到组群。答辩时用这笔交易做演示备份。

## 6. 之后（第 6–9 步，等 Huang 的正式结果）

```bash
python3 evidence/make_pack.py runs/<label>          # 生成 pack.json
python3 evidence/make_pack.py runs/<label> --check  # 自查
PACK=runs/<label> npx hardhat run scripts/anchor.ts --network sepolia
```
第 7 步的 `verify.py` 按 `docs/EVIDENCE_PACK_SPEC.md` §8 实现。第 8 步的 gas 和费用直接汇总 `anchors/*.json`。
