# 交接说明 · Li Bei → Huang Jingjing、Xue Xiaoyuan

更新：2026-11-05（数据已冻结，合约已部署 Sepolia）

| 我的任务 | 状态 |
|---|---|
| 1 下载、清洗、对齐日线 | ✅ 正式数据已下载、清洗并**冻结**，已提交到 `data/`（2018-01 至 2026-10-30）。**不要重新下载** |
| 2 SHA-256 数据清单 | ✅ `data/manifest.json`，正式 `snapshot_root` = `0x11ef5a74cafabd5f5481479c2b283adddbf581f607791cbeee53b590eec96552` |
| 3 证据包规范 | ✅ `docs/EVIDENCE_PACK_SPEC.md` ← **Huang 必读** |
| 4 合约 `anchor(root, runId)` + 本地测试 | ✅ 10 个合约测试和 11 个 Python 测试全部通过 |
| 5 部署测试网，用假数据跑通 | ✅ 已部署到 Sepolia：`0xFF49136AD55F17a57A594FCa964E18E941978c59`；假数据锚定一次成功：[Etherscan](https://sepolia.etherscan.io/tx/0x9ff15c46e0261a4e698e6b0d988c311050f1bdedf7cde8ed72455a8d989e86d7)（460,167 gas） |

拿到仓库后先执行一遍（见 README §0）：`npm install && pip install -r requirements.txt && npm run demo`，再跑 `python3 data/make_manifest.py --check` 确认数据一致。

**协作方式**：各自在自己的分支开发（如 `huang/engine`、`xue/analysis`），通过 Pull Request 合并到 `main`。上链由 Li Bei 负责，部署私钥不进仓库。

---

## 给 Huang：回测引擎怎么接

### 读哪个文件
**`data/processed/prices_aligned_long.csv`**（主文件）

| 列 | 含义 |
|---|---|
| `date` | NYSE 交易日（SPY 和 QQQ 都开盘的日子），2018-01 至 2026-10-30 |
| `asset` | `BTC` `ETH` `SPY` `QQQ` |
| `open,high,low,close` | **ETF 已做分红/拆股复权**（总收益口径）；加密货币为 Binance UTC 日 K（USDT 计价） |
| `volume` | 成交量 |
| `filled` | `true` 表示加密货币当天缺 K 线、用前收盘价补齐（这一天不应成交） |

- **T+1 开盘成交没有前视偏差**：加密货币 D 日的收盘在 UTC 24:00，晚于美股 D 日收盘，早于 D+1 日美股开盘。所以"D 日收盘出信号、D+1 日开盘成交"对四个资产都成立。
- 加密货币的周一收益包含了周末的涨跌，这是真实情况，不用处理。
- 只做加密货币、需要 7×24 日历的策略，用 `data/processed/crypto_native_long.csv`。
- 读之前先跑 `python3 data/make_manifest.py --check`，显示 OK 才说明数据和官方快照一致。

### 每个正式 run 输出一个证据包

```python
import sys; sys.path.insert(0, "path/to/bt-anchor")
from pathlib import Path
import shutil
from evidence.bt_evidence import (make_run_label, write_canonical_json, write_csv,
                                  write_code_manifest, build_pack)

label = make_run_label("ma_cross", seq=1)                  # ma_cross__20261110T120000Z__0001
d = Path("runs") / label
write_canonical_json({"spec_version": "1.0", "run_label": label, "strategy_id": "ma_cross",
                      "sample": {"start": "2018-01-02", "end": "2024-12-31", "split": "in_sample"},
                      "created_utc": label.split("__")[1], "engine": {"name": "huang_bt", "version": "0.1"}},
                     d / "run.json")
write_canonical_json(params, d / "params.json")             # 含 fee_bps, slippage_bps, fill
shutil.copyfile("data/manifest.json", d / "data_manifest.json")   # 逐字节复制，不要重写
write_code_manifest(d, ["engine.py", "strategies/ma_cross.py"], repo_root=".")
write_csv(trades_df, d / "trades.csv")      # 列：date,asset,side,qty,price,fee（可以加列）
write_csv(equity_df.reset_index(), d / "equity.csv", float_decimals=10)   # 列：date,nav,...
write_canonical_json(metrics, d / "metrics.json")   # total_return,cagr,ann_vol,sharpe,max_drawdown,n_trades
# 调参时：每组试过的参数都写进 trials.csv（列 trial,param_json,score），和最优那组放在同一个包里
build_pack(d)                                # 生成 pack.json；缺必需文件会直接报错
```

### 规则
1. **一定用 `write_csv` / `write_canonical_json` 写文件**，不要用 `df.to_csv()` 或 `json.dump()`，否则 verify 时复现不出同样的字节。
2. **同样的代码 + 同样的参数 + 同样的数据，必须产生逐字节相同的文件**。随机数要固定 seed，并写进 run.json；不要按 dict/set 的遍历顺序输出结果。自测方法：跑两遍，比较两次的 `pack.json` 是否一样。
3. 正式结果在**干净的 git commit** 上跑（`code_manifest.json` 里不能有 `-dirty`）。
4. 调参循环的中间结果**不用逐个上链**，但每一组都要写进 `trials.csv`。这样"总共试了几次"也会被锁在链上，这正是项目的卖点。
5. 跑完以后把 `runs/<label>/` 整个文件夹交给我（git push 或打包），由我生成证据包并锚定上链。

---

## 给 Xue：分析和写作能直接用的

- **相关性 / 风险平价**：`data/processed/close_aligned_wide.csv`，列为 `date,BTC,ETH,SPY,QQQ`，都是复权收盘价、对齐到交易日，可以直接 `pct_change()`。
- **数据源对比表（Birdeye vs OKX）**：我们正式用的是 **Binance 现货 BTCUSDT/ETHUSDT 日 K**（UTC 切日）和 **Yahoo Finance SPY/QQQ**（复权）。对比表里请加一行说明我们为什么选 Binance：免费、无需 API key、历史从 2017 年开始、UTC 切日规则明确。另外要注意 **USDT ≠ USD**，2022 年 5 月 UST 崩盘时 USDT 曾短暂脱锚。
- **数据质量**：`data/processed/data_quality_report.md` 记录了去重、缺失、异常值和复权处理，报告里可以直接引用。
- **成本表**：每次上链都会生成 `anchors/<label>.json`，里面有 `gas_used`、`effective_gas_price_wei`、`fee_wei`、`explorer_tx`。参考值：本地链（旧 gas 规则，等同目前主网）部署约 527k、锚定约 114k gas；Sepolia 已于 2026-10-06 升级 Glamsterdam（EIP-8037 提高了写入新存储的 gas），首次锚定实测 460,167 gas。第 8 步我会出正式统计。
- **演示**：`npm run demo` 会在本地链上依次演示部署、锚定、读回、试图覆盖（被拒绝）、链上 Merkle 证明（真文件通过、篡改的不通过），不需要钱包。测试网备份演示用上面任务 5 的那笔 Sepolia 交易。
- **引言和结论里的说法要准确**，请看规范 §9"能证明什么，不能证明什么"。特别注意：**锚定只能证明文件没被改，证明不了价格数据本身是对的**；历史区间上的"样本外"测试也证明不了我们事先没偷看过数据。

## 接口约定（改动前先在群里说）
- 哈希算法：SHA-256，按**文件原始字节**计算
- run label：`<strategy_id>__<YYYYMMDDTHHMMSSZ>__<seq4>`，runId = SHA-256(label)
- 证据包规范版本：v1.0
