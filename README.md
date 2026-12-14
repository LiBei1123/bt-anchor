# BT-Anchor 跨资产回测与链上证据

MSBD5017 小组项目（Trade track · Topic 1）。使用 BTC、ETH、SPY、QQQ 日线比较交易策略与资金配置，并将正式运行的数据清单、参数、成交、净值、指标和已记录候选试验封装成证据包，以 Merkle root 登记到 Sepolia。

| 成员 | 主要交付 |
|---|---|
| Huang Jingjing | 成交引擎、均线与 RSI、买入持有、网格选参、正式重复实验、等额资金组合 |
| Li Bei | 数据清洗冻结、SHA-256 清单、证据规范、合约、锚定、验证与成本统计 |
| Xue Xiaoyuan | 数据源比较、相关性聚类、逆波动率与 ERC、跨周期组合分析、图表与报告 |

详细序列化及哈希规则见 [证据包规范](docs/EVIDENCE_PACK_SPEC.md)。

## 1 项目状态与实验口径

| 实验 | 选参区间 | 评估区间 | 输出状态 |
|---|---|---|---|
| 正式单资产策略 | 2018-01-02 至 2023-12-31 | 2024-01-01 至 2026-10-30 | 每批 24 包，20261107T130338Z 批次有保存的 Sepolia 回执 |
| Huang 等额资金组合 | 2018-01-02 至 2023-12-31 | 2024-01-01 至 2026-10-30 | 12 个子账户组合，尚待标准证据封装和锚定 |
| Xue 三种配置对照 | 2022-01-01 至 2024-12-31 | 2025-01-01 至 2025-12-31 | 等权、逆波动率、ERC 分析，尚未锚定 |

比较结果时应同时注明实验与区间。仓库保存 20261106T143127Z 和 20261107T130338Z 两个正式批次，各 24 包。已有回执对应后一个批次。

## 2 安装与快速检查

所有命令在项目根目录运行。Python 需要 3.10 或更高版本，Node.js 使用兼容 Hardhat 3 的版本（原项目使用 Node.js 22 或更高版本）。Python 依赖已统一到根目录 requirements.txt，包含 SciPy 和 Matplotlib。

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci
python data/make_manifest.py --check
python -m pytest tests_py -q
npm test
```

Windows PowerShell 激活环境使用 `.venv\Scripts\Activate.ps1`。仅分析现有结果可先安装 Python 依赖，合约相关操作需要 Node.js 依赖。

此前核查记录为 18 项 Python 测试通过、24 份有回执的正式包通过离线验证。合约历史测试记录为 10 项通过，实际状态以本机输出为准。

## 3 数据与目录

正式主表是 `data/processed/prices_aligned_long.csv`，包含 date、asset、OHLC、volume、filled。相关性入口为 `close_aligned_wide.csv`。

- BTC、ETH 使用 Binance 现货 BTCUSDT / ETHUSDT 的 UTC 日 K，USDT 计价。
- SPY、QQQ 使用 Yahoo Finance 数据，OHLC 按复权系数调整，USD 计价。
- 主表对齐共同美股交易日，共 2,220 日、8,880 行，覆盖 2018 年初至 2026-10-30。
- 加密周一跨日收益包含周末变化。原生加密日历见 `crypto_native_long.csv`。
- filled 标记前收盘填充日，成交引擎跳过这些日期的交易。当前质量报告中的对齐加密填充数为零。

仓库已提供冻结数据，复现先检查清单。若需要建立新快照，请在独立副本中运行以下命令，随后审阅数据质量和新的验证约定。重新下载可能改变 Yahoo 历史复权值及文件哈希。

```bash
python data/download_data.py
python data/clean_align.py
python data/make_manifest.py
```

默认下载区间为 2018-01-01 至 2026-10-30。原回执仍对应原快照，新快照需要审阅 verify.py 中的官方快照约定。

```text
data/                         原始数据、处理结果、质量报告与清单
huang/experiment.py           成交引擎、策略及开发实验
huang/formal.py               正式选参、重复运行与证据封装
huang/portfolio.py            等额初始资金多策略组合
xue/                          风险配置、相关性、组合分析及价差工具
experiments/huang/formal/      正式批次汇总、耗时及验证元数据
runs/                         单次正式运行的标准证据包
portfolio_results/            Huang 与 Xue 的组合研究输出
evidence/                     规范化写入、SHA-256、Merkle 工具
contracts/BacktestAnchor.sol   Solidity 登记合约
scripts/                      上链、本地演示、篡改与成本汇总
anchors/                      保存的链回执与费用汇总
ignition/                     部署模块与部署记录
tests_py/                     Python 测试
test/                         合约测试
docs/                         规范、研究报告与答辩材料
verify.py                     独立验证器
```

<a id="formal"></a>
## 4 正式单资产策略实验

### 策略与成交假设

- 均线网格为 fast=[5,10,20]、slow=[50,100,200]，短均线高于长均线时持仓。
- RSI 网格为 period=[7,14,21]、low=[20,30]、high=[70,80]，低于下限买入，高于上限清仓。平滑使用 alpha=1/period、adjust=False、min_periods=period。
- 买入持有在区间内具有前日信号时开盘买入，首次数据日缺少前日信号时等待一天。
- D 日收盘信号在下一对齐交易日开盘执行，单边手续费 10 bps、滑点 5 bps。
- 单资产初始资金 100000，只做多、允许碎股、无杠杆，期末按收盘估值。填充日跳过成交，下一日采用最新前日信号。
- 样本外重置资金及实际持仓，保留此前数据进行指标预热。
- 四资产共 88 次候选评估，按样本内 Sharpe 最大值选参，同分取网格首项，保存全部候选表。现有正式记录未使用 Claude 辅助选参。

### 运行与产物

```bash
python -m huang.formal --workers 4
```

实现要求干净 Git 提交，并先检查冻结数据。ZIP 副本缺少 Git 历史时，正式来源验证或新正式运行需另行获取原仓库及对应提交。

每资产 × 策略 × 区间生成一个目录，共 4 × 3 × 2 = 24 包。每包计算两次，比较全部文件哈希及 pack.json。耗时位于包外。同一标签的运行目录已存在时会报错。

| 位置 | 内容 |
|---|---|
| runs/huang_*__<UTC>__0001/ | 样本内标准包 |
| runs/huang_*__<UTC>__0002/ | 样本外标准包 |
| experiments/huang/formal/<UTC>/summary.csv | 所选参数、收益、Sharpe、回撤和一致标记 |
| 同目录 timings.csv | 候选及两次最终计算耗时 |
| 同目录 verification.json | 提交、进程、包数、候选数和墙钟时间 |

20261107 批次记录四进程约 0.882 秒，20261106 批次约 3.205 秒，均记录 24 包重复一致。耗时依赖机器和运行条件。

`python -m huang.experiment --workers 4` 是开发入口，会写入 experiments/huang/<asset>/<strategy>/ 等开发结果路径。正式交付使用 huang.formal。

<a id="huang-portfolio"></a>
## 5 Huang 等额资金组合

总资金 100000，三种策略各分配 1/3，再分别等分四资产，共 12 个独立子账户，各初始约 8333.33。期内不定期再平衡，盈亏和空仓现金留在自身，总净值为各子账户净值之和。

该入口重新评估 88 个候选。碎股和比例成本假设允许按预算缩放原引擎的金额、数量和费用，成交价格保持原报价口径。默认输出目录已存在时拒绝覆盖，重跑使用新目录：

```bash
python -m huang.portfolio --output portfolio_results/huang_equal_weight_repeat --initial-cash 100000
```

已有 portfolio_results/huang_equal_weight/summary.csv 记录：

| 区间 | 期末资产 | 总收益 | Sharpe | 最大回撤 | 成交数 |
|---|---:|---:|---:|---:|---:|
| 样本内 | 452583.17 | 352.58% | 0.9750 | -44.11% | 94 |
| 样本外 | 152039.56 | 52.04% | 0.7281 | -27.33% | 52 |

该次墙钟约 1.640 秒，包含选参、两区间各两次计算及大部分写入，数据预检查在计时前。区间 CSV 与 metrics 两次输出字节一致。

根目录保存 summary.csv、config.json、trials.csv、timings.csv、verification.json、code_manifest.json。in_sample/ 与 out_of_sample/ 各包含：

| 文件 | 内容 |
|---|---|
| trades.csv | 策略、资产、信号日、数量、价格、手续费和名义金额 |
| equity.csv | 组合净值、现金、持仓市值、单位净值、日收益 |
| strategy_equity.csv | 每策略每日汇总 |
| sleeve_equity.csv | 策略与资产子账户的每日金额及数量 |
| allocations.csv | 初始分配和所选参数 |
| metrics.json | 收益与风险指标 |

同日成交按 date/strategy/asset 排序，不能据此推断盘中先后。舍入求和需合理浮点容差。保存的配置标记为开发实验，代码清单带 -dirty，仍需标准证据封装和正式锚定。

<a id="xue-analysis"></a>
## 6 Xue 相关性与风险配置研究

### 复现与方法

依赖已包含在根目录 requirements.txt。默认输出目录已有结果，重跑应指定新目录：

```bash
python -m xue.study --output portfolio_results/xue_analysis_repeat
```

当前实现读取 runs/ 中 20261107T130338Z 批次的样本内 trials.csv 作为候选网格，再按 2022—2024 年重算得分，需保留这些输入文件。输出目录已存在时创建会失败。

- 简单日收益使用 pct_change(fill_method=None)。2022—2025 年描述性分析包括 Pearson 相关、60 个交易日滚动相关和平均连接聚类，距离 sqrt((1-rho)/2)。
- 每区间开始前取 60 条收益估计初始权重，资金 100000。2025 年重置资金及实际持仓，指标保留历史预热。
- 等权为每资产 25%；逆波动率按标准差倒数分配；ERC 使用协方差及坐标下降求解，令初始估计方差贡献各为 25%。
- 每资产预算均分三种策略，期内不定期再平衡。初始资产风险估计与实际策略风险可因空仓和权重漂移产生差异。
- 2022—2024 为连续样本内净值的年度切片，2025 为锁参后的历史样本外检查。含 2025 年的描述性相关矩阵未进入初始权重。

### 已有结果与输出

portfolio_results/xue_analysis/annual_metrics.csv 中 2025 年结果为：

| 配置 | 总收益 | 年化波动 | Sharpe | 最大回撤 |
|---|---:|---:|---:|---:|
| 等权 | 5.69% | 24.85% | 0.348 | -23.96% |
| 逆波动率 | 11.26% | 17.33% | 0.707 | -17.43% |
| ERC | 11.13% | 17.43% | 0.697 | -17.52% |

2023、2024 年风险配置的样本内上涨幅度小于等权，完整年度取舍见指标表及报告。

| 文件 | 内容 |
|---|---|
| trials.csv、locked_parameters.csv | 重算候选和锁定参数 |
| correlations.csv、rolling_correlations.csv、clusters.csv | 分期、滚动相关与聚类 |
| allocation.csv | 估计窗口、初始权重和风险贡献 |
| portfolio_nav.csv、portfolio_trades.csv | 各期各配置净值、回撤及成交 |
| annual_metrics.csv、cost_summary.json | 年度指标及成本汇总 |
| *.png | 相关聚类、滚动相关、配置、净值回撤和年度对比图 |

### Birdeye 与 OKX 价差工具

数据源覆盖、粒度、限频及口径比较见 [整合报告](docs/XUE_REPORT.md)。取得配对历史行情，并完成同标的、UTC 日线和 USD 计价标准化后，可输入两份含 date,close_usd 列的 CSV：

```bash
python -m xue.price_gap birdeye.csv okx.csv --output price_gap.csv
```

工具按共同日期计算 10000 × (Birdeye收盘 / OKX收盘 − 1)，输出逐日偏差并打印匹配数、带符号均值、绝对偏差中位数和第 95 百分位。输出文件须为新文件。目前项目未包含可复核的配对历史价差实测。

## 7 证据包与验证

正式核心文件为 run.json、params.json、data_manifest.json、code_manifest.json、trades.csv、equity.csv、metrics.json，选参记录保存在 trials.csv，pack.json 保存哈希与 Merkle root。

实现按文件原始字节计算 SHA-256，文件名进入叶哈希，叶子按路径排序，叶和内部节点使用不同前缀，奇数末节点直接升层。runId = SHA256(UTF-8(run_label))。细节见 [规范](docs/EVIDENCE_PACK_SPEC.md)。

### 核对已有结果

```bash
python verify.py --all --offline
python scripts/tamper_demo.py --offline
```

--all 选择有本地回执的正式包，当前为 24 个。离线模式检查文件、重建根、运行标识和冻结快照，跳过链查询。篡改演示使用临时副本。若篡改者同时重建包，本地可能自洽，此时需要与原链上 root 核对。

可连接 Sepolia 后运行：

```bash
python verify.py --all
python verify.py runs/huang_btc_ma__20261107T130338Z__0002 --rerun
python scripts/tamper_demo.py
```

RPC 优先级为 --rpc URL、环境变量 SEPOLIA_RPC_URL、内置公开端点。读取验证无需钱包。--rerun 额外检查源码身份，并重算 trades.csv、equity.csv、metrics.json 的字节。缺少原 Git 提交时完整来源验证受限。

只检查已有包或导出单文件证明：

```bash
python evidence/make_pack.py runs/huang_btc_ma__20261107T130338Z__0002 --check
python evidence/make_pack.py runs/huang_btc_ma__20261107T130338Z__0002 --proof equity.csv
```

## 8 本地演示与测试网上链

### 本地演示

```bash
npm run demo
```

该命令先生成假数据证据包，再在本地执行部署、锚定、读回、防覆盖及 Merkle 证明演示。需要 Node.js 依赖和命令中的 python3，本地演示无需钱包。

### 已有部署与新包锚定

Sepolia chain ID 为 11155111，现有合约为 `0xFF49136AD55F17a57A594FCa964E18E941978c59`，地址记录位于 ignition/deployments/chain-11155111/deployed_addresses.json。验证器信任的团队地址为 `0xab4b27786a22FB5976989bDF37854e449D308fA6`。

anchor(root, runId) 对每个提交者地址及运行 ID 写入一次，保存 root、时间、区块、序号。getRecord、isAnchored 用于读取，verifyProof 用于单文件包含证明。文件与回执保存在链下。

要提交新的已准备证据包，先配置 Hardhat keystore：

```bash
npx hardhat keystore set DEPLOYER_PRIVATE_KEY
npx hardhat keystore set SEPOLIA_RPC_URL
```

以下将占位符替换为新运行目录，生成、检查后提交：

```bash
python evidence/make_pack.py runs/<new_run_label>
python evidence/make_pack.py runs/<new_run_label> --check
PACK=runs/<new_run_label> npx hardhat run scripts/anchor.ts --network sepolia
```

PowerShell 先设置 `$env:PACK="runs/<new_run_label>"`，再单独执行 npx hardhat 命令。脚本写 anchors/<run_label>.json，已存在回执或重复链记录会拒绝。签名地址应与预期提交者一致。

需要独立测试部署时可运行：

```bash
npx hardhat ignition deploy ignition/modules/BacktestAnchor.ts --network sepolia
```

配置也支持 chainlab 网络，需设置 CHAINLAB_RPC_URL。更改部署、网络或团队身份时需同步审阅部署记录及 verify.py 中链、提交者和快照约定。

## 9 成本与局限

- 年化使用 252 个对齐交易日，Sharpe 无风险利率取零，最大回撤以负值表示。
- 保存的正式 24 笔回执合计 6,343,752 gas，中位数 264,327 gas，约 0.00581642 Sepolia ETH；首笔假数据演示另计。
- 正式包平均 66.5 KiB，文件在链下，root 和登记元数据在链上。
- `python scripts/gas_report.py` 会重新汇总回执，并更新 anchors/summary.csv 与 docs/GAS_REPORT.md。测试网费用不能直接视为实际货币开支。
- 加密和 ETF 收盘时刻不同，USDT/USD 未转换。复权成交、碎股、固定比例成本及未模拟市场冲击限制了实盘解释。
- 历史样本外具有回顾性局限。链上登记绑定已提交字节与时间，价格正确性、策略质量、未提交探索和归档完整性需额外证据。
- 组合证据包整合、正式锚定、滚动样本外和两源实际价差测量仍待完成。

## 10 进一步阅读与交付

- [证据包规范](docs/EVIDENCE_PACK_SPEC.md)
- [数据质量报告](data/processed/data_quality_report.md)
- [整合研究报告](docs/XUE_REPORT.md)
- [成本报告](docs/GAS_REPORT.md)
- [原始分工交接](HANDOFF.md)

交付时保留源码、数据清单、参数、相关完整结果和验证记录，维持原目录层级。组合结果在 portfolio_results/，正式包在 runs/，链回执在 anchors/。版本提交和上链时机由团队按实际交付流程决定。
