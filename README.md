# ETF Quant Lab

<div align="center">

**A 股 ETF 周频轮动量化研究平台**

[![Version](https://img.shields.io/badge/version-0.5.0-blue)](https://github.com/diandengcaigo/ETF/releases)
[![Tests](https://img.shields.io/badge/tests-245%20passed-brightgreen)]()
[![Lint](https://img.shields.io/badge/ruff-0%20errors-brightgreen)]()
[![License](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11+-blue)]()

*模块化 · 可信回测 · Gate A/B/Paper 时序一致性*

</div>

---

## 是什么

ETF Quant Lab 是一个面向个人长期维护的 A 股 ETF 量化研究平台。从免费历史日线开始，贯穿**数据抓取 → 不可变快照 → Point-in-Time 特征 → 透明回测 → 滚动窗口验证 → 模拟交易**的完整链路。

**不接券商，不持真实密钥，不自动下单。** 纯研究用途。

## 为什么选它

| 特性 | 说明 |
|------|------|
| **Gate A 数据可信** | Bitemporal 双时态 + 不可变快照 + PIT 复权，杜绝未来信息泄漏 |
| **Gate B 研究可信** | 11 个因子 + PIT 截面变换 + 覆盖率分析 |
| **透明回测** | 纯 Python 事件循环 + 整手舍入 + 确定性复现 + 会计恒等式 |
| **滚动窗口** | 训练/测试分离 + OOS 稳定性指标 |
| **Paper 模拟** | 信号审批状态机 + Kill Switch + Shadow Mode |
| **多数据源** | AKShare / Tushare / LocalCSV + DuckDB 查询 |
| **CLI 工具** | `etf-lab run/compare/validate/fetch/report` |

## 快速开始

```bash
# 克隆
git clone https://github.com/diandengcaigo/ETF.git
cd ETF

# 安装
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,providers]"

# 初始化数据
python scripts/bootstrap_universe.py --category EQUITY_ETF

# 运行第一个回测
etf-lab run --strategy equal_weight --start 2024-01-01 --end 2024-12-31

# 多策略对比
etf-lab compare --strategies momentum_top1,equal_weight,cash \
    --start 2022-01-01 --end 2025-12-31 \
    --universe configs/instruments/industry_etf_v1.yaml
```

## 实证结果

使用 12 只 ETF（2 宽基 + 10 行业）的滚动窗口回测：

| 策略 | 收益 | 夏普 | 正窗口 |
|------|------|------|--------|
| 现金 | 0.0% | 0.00 | 0/2 |
| 等权 | 29.5% | 4.07 | 2/2 |
| 动量 Top-1 | 246.6% | 2.12 | 2/2 |
| 多因子 | 246.6% | 2.12 | 2/2 |

> 实证报告：`python scripts/empirical_report.py`
> HTML 输出：`artifacts/reports/empirical_v0.4.html`

## 架构

```
┌──────────────────────────────────────────────────┐
│                ETF Quant Lab                      │
│                                                   │
│  Gate A (数据层)    Gate B (研究层)   回测层       │
│  ┌──────────────┐  ┌──────────────┐ ┌──────────┐ │
│  │ Bitemporal   │→│ 11 Factors   │→│ Engine   │ │
│  │ SnapshotBundle│ │ CrossSection │ │ Audit    │ │
│  │ PIT TR       │  │ Coverage     │ │ WalkFwd  │ │
│  └──────────────┘  └──────────────┘ └──────────┘ │
│        ↓                 ↓               ↓       │
│  ┌──────────────────────────────────────────┐    │
│  │  Paper 执行层                             │    │
│  │  Account · Kill Switch · Shadow Mode      │    │
│  └──────────────────────────────────────────┘    │
│                                                   │
│  Providers: AKShare · Tushare · LocalCSV · DuckDB │
└──────────────────────────────────────────────────┘
```

## 项目结构

```
ETF/
├── src/etf_quant_lab/     # 核心代码 (34 模块)
│   ├── domain/            # 领域模型 (Bitemporal, Calendar, Models)
│   ├── providers/         # 数据源 (AKShare, Tushare, LocalCSV)
│   ├── storage/           # 存储 (Snapshot, Bundle, Lineage, DuckDB)
│   ├── backtest/          # 回测 (Engine, Portfolio, Settlement, WalkForward)
│   ├── features/          # 因子 (11 factors + CrossSection)
│   ├── strategies/        # 策略 (Baselines, Momentum, MultiFactor, Clock)
│   ├── paper/             # 模拟交易 (Account, KillSwitch, Shadow)
│   ├── risk/              # 风控 (STOP Engine)
│   └── reporting/         # 报告 (Comparison, HTML, MLflow, DualView)
├── configs/               # YAML 配置
│   ├── instruments/       # ETF Universe (宽基 + 行业)
│   ├── strategies/        # 策略参数
│   └── stop_conditions/   # STOP 条件
├── tests/                 # 测试 (15 文件, 245 用例)
├── scripts/               # 运维脚本
├── docs/                  # 文档 (11 篇)
└── data/                  # 数据 (不提交 Git)
```

## 技术栈

| 组件 | 技术 |
|------|------|
| 语言 | Python 3.11+ |
| 数据格式 | Parquet (Canonical), CSV (Fallback) |
| 查询加速 | DuckDB |
| 数据校验 | Pandera |
| 领域模型 | Pydantic v2 |
| 数据源 | AKShare, Tushare, LocalCSV |
| 实验追踪 | MLflow (可选) |
| 代码质量 | ruff, mypy, pytest (245 测试) |

## 文档

- [完整技术方案书 v6.3.4](docs/ETF_Quant_Lab_A股ETF周频轮动平台技术方案书_v6.3.4_时序一致性会计边界与证据链加固版.docx)
- [PM 审阅补充建议](docs/v6.3.4_补充建议_基于PM审阅.md)
- [Sprint 执行计划 v1.0](docs/Sprint执行计划_v1.0.md)
- [假设检验报告 v0.4](docs/hypothesis_check_v0.4.md)
- [分红数据评估](docs/dividend_evaluation.md)
- [发布说明](docs/RELEASE_NOTES_v0.2.0.md)

## CLI 命令

```bash
etf-lab run       # 运行回测
etf-lab compare   # 多策略对比
etf-lab validate  # 数据质量验证
etf-lab fetch     # 获取数据
etf-lab report    # 生成 HTML 报告
```

支持 `--config` 加载策略 YAML，`--universe` 加载 Universe 配置。

## 版本历史

| 版本 | 里程碑 |
|------|--------|
| v0.1.0 | Gate A + Gate B + 回测引擎 (175 tests) |
| v0.2.0 | CLI + AKShare retry + 12 ETF Universe (220 tests) |
| v0.3.0 | 滚动窗口 + 分红 + DuckDB + 11 因子 (228 tests) |
| v0.4.0 | Paper 执行层 + 实证报告 (245 tests) |
| v0.5.0 | LocalCSV + 多因子策略 (245 tests) |

## 重要声明

教育与研究用途。历史回测不代表未来表现。不是投资建议，不承诺收益。

## 许可证

MIT License
