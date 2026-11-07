# 等额资金多策略组合：实现与上传说明

本次补充了原先缺少的组合账户。原有 12 组独立结果仍保留，没有改写旧引擎或旧证据包。

## 分配规则

总资金 100000，均线、RSI、买入持有各分配 1/3；每个策略内部再等分 BTC、ETH、SPY、QQQ，各子账户初始约 8333.333333。总计 12 个独立资金子账户。

这是“初始等额、不再平衡”，不是每天强制保持等权。子账户盈亏保留在自身，策略空仓现金不会借给其他策略。总净值为子账户净值之和。

手续费 10 bps，滑点 5 bps，沿用前日信号、下一对齐交易日开盘成交。允许碎股，无固定最低手续费，因此原引擎 100000 账户的金额、数量、手续费按预算比例缩放在此模型下与直接按小资金运行等价；成交价格不缩放。

参数重新在 2018-01-02 至 2023-12-31 做 88 次候选评估，按样本内 Sharpe 选择，同分取首组；不依赖已保存的 summary.csv。样本外为 2024-01-01 至 2026-10-30，重置资金与实际持仓，保留历史指标预热。

资产采用 USDT/USD 的原研究口径，未经外汇转换；ETF 复权报价、加密日线边界、流动性与执行延迟限制均沿用原实验，不代表实盘可实现。

## 运行

在项目根目录：

```powershell
python -m pytest tests_py -q
python -m huang.portfolio
```

默认输出目录已存在时拒绝覆盖。重跑请给新目录：

```powershell
python -m huang.portfolio --output portfolio_results/huang_equal_weight_repeat --initial-cash 100000
```

## 本次结果

| 区间 | 期末资产 | 总收益 | Sharpe | 最大回撤 | 成交数 |
|---|---:|---:|---:|---:|---:|
| 样本内 | 452583.17 | 352.58% | 0.9750 | -44.11% | 94 |
| 样本外 | 152039.56 | 52.04% | 0.7281 | -27.33% | 52 |

总墙钟约 1.64 秒，包括重新选参、两区间各两次计算及大部分写入，不包含预先的数据清单检查。两次结果 CSV/metrics 字节一致，耗时不参与一致性比较。

全套测试 16 passed（6.54 秒）。新增 3 项组合测试验证：等额预算；净值与现金、持仓之和；策略汇总与组合汇总相等；从逐笔日志重建现金及数量；资金翻倍时金额/费用同比缩放、收益率不变；重复一致；拒绝缺日期与无效资金。

## 文件含义

portfolio_results/huang_equal_weight/ 下：
- summary.csv：两个区间的组合指标。
- config.json：资金、成本、分配和区间说明。
- trials.csv：重新选择参数的 88 次评估，标明资产和策略。
- timings.csv：每区间两次组合计算耗时，不包含单独 trial 耗时。
- verification.json：两次输出一致与总耗时。
- code_manifest.json：当前源文件指纹。因新代码尚未提交，提交带 -dirty，这是开发实验，不能称已完成干净提交的正式锚定包。
- in_sample/ 和 out_of_sample/：
  - trades.csv：合并逐笔成交，带 strategy、asset、signal_date、qty、price、fee、notional。
  - equity.csv：组合每日金额 nav、现金、持仓市值、归一化 nav_unit、daily_return。
  - strategy_equity.csv：每个策略每日金额、现金、持仓市值。
  - sleeve_equity.csv：每个策略与资产子账户每日金额、数量及现金。
  - allocations.csv：初始分配与各子账户参数。
  - metrics.json：组合收益与风险指标。

trades.csv 同一天不同子账户的排列按 date/strategy/asset 稳定排序，不代表真实盘中跨资产先后。输出小数位舍入可能造成末位求和差异，应采用合理浮点容差。

## GitHub 上传清单

本次新增源代码与说明：
1. huang/portfolio.py
2. tests_py/test_portfolio.py
3. docs/HUANG_PORTFOLIO.md

本次新增结果：完整上传 portfolio_results/huang_equal_weight/，包括两个区间全部 CSV/JSON。
该目录未被 .gitignore 忽略，可正常 git add。网页上传须保留路径，不要把结果扔进原 runs 目录或覆盖旧包。

命令方式（需要用户自行执行或另行授权）：

```powershell
git add huang/portfolio.py tests_py/test_portfolio.py docs/HUANG_PORTFOLIO.md portfolio_results/huang_equal_weight
git commit -m "Add equal-capital multi-strategy portfolio and results"
git push origin huang/engine
```

没有自动提交、推送或上链。SESSION_HANDOFF.md 是此前生成的未提交交接文件，本次未修改；其“组合未实现”相关状态应以本说明为补充。若需要这次组合结果正式上链，应在干净提交上另行运行与封装标准证据包；当前目录不是 v1.0 正式证据包。
