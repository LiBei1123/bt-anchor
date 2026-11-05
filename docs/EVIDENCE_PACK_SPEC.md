# 证据包规范 Evidence Pack Spec v1.0

负责人：Li Bei。参考实现：`evidence/bt_evidence.py`。
**全组必须调用这个文件里的函数来写 JSON/CSV、算哈希，不要自己另写一套。** 一个空格、一个换行不一样，SHA-256 就对不上。

---

## 1. 目的

每一次回测（run）产出一个文件夹，叫**证据包**。我们对文件夹里每个文件算 SHA-256，用这些哈希建一棵 Merkle tree，把 **Merkle root** 和 **runId** 写进链上合约 `BacktestAnchor`。之后任何人拿到这个文件夹，都可以：
1. 重新计算每个文件的哈希和 Merkle root，与链上记录比对，确认文件**一个字节都没改过**；
2. 用其中的数据、参数、代码重新跑一遍回测，确认结果**能复现**。

## 2. 文件夹结构

文件夹名 = run label（见 §6），统一放在 `runs/` 下。

```
runs/ma_cross__20261110T120000Z__0001/
├── run.json             必需  这次 run 的元信息
├── params.json          必需  策略参数（规范化 JSON）
├── data_manifest.json   必需  data/manifest.json 原样复制（逐字节复制，不要重写）
├── code_manifest.json   必需  产生结果的源代码文件哈希 + git commit
├── trades.csv           必需  逐笔成交日志
├── equity.csv           必需  每日净值
├── metrics.json         必需  汇总指标
├── trials.csv           可选  调参时试过的全部参数组合及得分（见 §2.3）
├── logs/...             可选  其他任何文件，也会成为叶子
└── pack.json            自动生成，是索引文件，**不是**叶子
```

除了 `pack.json` 和以 `.` 开头的隐藏文件，文件夹里的**所有**文件都是叶子。多一个、少一个文件，验证都会失败。

### 2.1 必需字段

| 文件 | 必需字段 / 列 | 说明 |
|---|---|---|
| `run.json` | `spec_version`="1.0"、`run_label`、`strategy_id`、`sample`{`start`,`end`,`split`: "in_sample"/"out_of_sample"/"full"}、`created_utc` | 其他字段可以自由添加，例如 `engine`{name,version}、`seed`、`description` |
| `params.json` | 策略的全部参数，包括 `fee_bps`、`slippage_bps`、`fill`（如 `"next_open"`） | 改了参数就是一次新的 run |
| `trades.csv` | `date,asset,side,qty,price,fee` | `side` 取 `BUY` 或 `SELL`；可以加列（如 `slippage`、`notional`） |
| `equity.csv` | `date,nav` | 每个交易日一行；可以加列（如 `cash`、`ret`） |
| `metrics.json` | `total_return`、`cagr`、`ann_vol`、`sharpe`、`max_drawdown`、`n_trades` | 比例用小数（0.12 表示 12%），不用百分数 |

### 2.2 code_manifest.json
调用 `write_code_manifest(pack_dir, [引擎和策略的 .py 文件...], repo_root)` 生成，内容包括每个源文件的 SHA-256 和 `git rev-parse HEAD`。如果工作区有未提交的改动，commit 后面会带 `-dirty`。**正式结果必须在干净的 commit 上跑，不能带 `-dirty`。**

### 2.3 trials.csv（对付回测过拟合）
调参（网格搜索或 Optuna）时，**每一组试过的参数**都写一行，列为 `trial,param_json,score`。只把最好的那组单独做成一个 run，同时把 trials.csv 放进同一个证据包。这样"总共试了多少次"也被锁在链上，后面算 Deflated Sharpe Ratio 时可以直接引用这个次数。

## 3. 规范化 JSON（canonical JSON）

一律用 `write_canonical_json(obj, path)` 写，规则如下：
- key 按字典序排序，没有空格（`separators=(",",":")`），UTF-8 编码，不转义中文；
- 浮点数先四舍五入到小数点后 10 位，`-0.0` 写成 `0.0`；
- 不允许 NaN 和 Inf，碰到会直接报错。缺失值请用 `null`；
- 文件末尾有且只有一个 `\n`。

## 4. 规范化 CSV

一律用 `write_csv(df_or_rows, path, header=None, float_decimals=8)` 写，规则如下：
- UTF-8 编码，换行用 LF（`\n`），第一行是表头，逗号分隔；
- 浮点数固定小数位，默认 8 位（`equity.csv` 可以用 10 位）；整数原样输出；
- 日期写成 `YYYY-MM-DD`，布尔值写成 `true` / `false`，缺失值留空；
- DataFrame 的 index **不会**写出。如果需要日期列，先 `reset_index()`。

## 5. Merkle tree 构造

用 SHA-256（和 Bitcoin 同一个哈希函数），但是**修正了 Bitcoin 的两个弱点**：

```
fileHash  = SHA256(文件原始字节)
leaf      = SHA256(0x00 || name || 0x00 || fileHash)      name = 包内相对路径（ASCII，用 / 分隔）
node      = SHA256(0x01 || left || right)
叶子顺序   = 按 name 字典序排序
奇数个节点 = 最后一个节点直接升到上一层（不复制）
root      = 最上层那一个节点（只有 1 个叶子时，root = 该 leaf）
```

- **0x00 / 0x01 前缀（域分离）**：叶子和内部节点的哈希不会混淆，无法拿内部节点冒充叶子（second-preimage 攻击）。
- **name 进入叶子哈希**：把 `trades.csv` 的内容改名成 `equity.csv`，root 会变。
- **奇数节点不复制**：Bitcoin 的做法是复制最后一个节点，这会让 `[a,b,c]` 和 `[a,b,c,c]` 得到同一个 root（CVE-2012-2459）。我们直接把它升上去，避免这个问题。
- **单个文件的 inclusion proof**：`python3 evidence/make_pack.py runs/<label> --proof equity.csv`。合约里的 `verifyProof()` 用同样的规则在链上校验，证明长度为 log₂(N)。

数据快照 `data/manifest.json` 里的 `snapshot_root` 也用这套规则计算，叶子 name 是 `raw/...`、`processed/...`。

## 6. run label 和 runId

```
run_label = <strategy_id>__<YYYYMMDDTHHMMSSZ>__<seq4>      例：ma_cross__20261110T120000Z__0001
            strategy_id 只能用 [a-z0-9_]；时间用 UTC；seq 是 4 位序号
runId     = SHA256(UTF-8(run_label))   → bytes32
```
用 `make_run_label(strategy_id, seq)` 生成。

## 7. 上链

合约：`contracts/BacktestAnchor.sol`

| 函数 | 作用 |
|---|---|
| `anchor(bytes32 root, bytes32 runId)` | 写入一条记录并发出 `Anchored(submitter, runId, root, index, timestamp)` 事件 |
| `getRecord(submitter, runId)` | 返回 `(root, timestamp, blockNumber, index)` |
| `isAnchored(submitter, runId, root)` | 返回 bool |
| `anchorCount(submitter)` | 该地址累计上链的 run 数（trial counter） |
| `verifyProof(root, name, fileHash, proof[], isRight[])` | 在链上校验单个文件的 Merkle 证明 |

设计要点（回应老师提过的 design flaw，见 Anchorpoint 的例子）：
- **write-once**：同一个 `(submitter, runId)` 只能写一次，不能覆盖，也不能删除；
- **没有 owner、admin、upgrade 函数，也不收 ETH**：我们自己也改不了记录，合约里没有后门，也没有资金托管责任；
- **记录以 (submitter, runId) 为键**：别人抢先用我们的 runId 上链也没有用，因为验证时只认组里公开的那个地址；
- 每次上链生成 `anchors/<run_label>.json`，记录 tx hash、区块号、gas、Etherscan 链接。这个文件**不放进证据包**，否则包的 root 会变。

## 8. 验证流程（verify.py 将按此实现）

1. 用 `check_pack(dir)` 重算每个文件的哈希，与 `pack.json` 比对，并检查有没有多出或缺少的文件；
2. 从全部文件重算 Merkle root；
3. 从 `run_label` 重算 runId；
4. 读链：`getRecord(TEAM_ADDRESS, runId)`，确认 root 一致，并取出区块时间；
5. 比对 `data_manifest.json` 的 `snapshot_root` 和官方数据快照；
6. （可选）用 `code_manifest.json` 里的 commit 和 `params.json` 重跑回测，比较 `metrics.json`。

## 9. 能证明什么，不能证明什么（报告里要写）

| ✅ 能证明 | ❌ 不能证明 |
|---|---|
| 这些文件在区块时间 T 时已经存在，之后一个字节都没改过 | 价格数据本身是对的（anchor 证明的是"没被改"，不是"是真的"） |
| 某个地址总共上链了多少个 run（trial counter） | 我们没有在链下多跑、却不上链的 run（只有在约定"每个 run 都上链"时才有约束力） |
| 调参时试过的全部组合（trials.csv） | 对历史区间做的"样本外"测试，我们事先没偷看过数据。真正的样本外只能靠 forward test：参数先上链，之后才产生数据 |

## 10. 版本

修改本规范要升 `spec_version`，并且全组同意。v1.0 发布于 2026-11-05。
