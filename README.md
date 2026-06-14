# ETF Quant Lab

## A 股 ETF 周频轮动量化研究平台

模块化开源集成、可信回测、Gate A/B/Paper 时序一致性、会计边界与证据链加固版。

### 核心定位

面向个人长期维护的 A 股 ETF 量化研究平台。从免费历史日线开始，依次完成数据抓取、不可变快照、质量门禁、交易日历、Point-in-Time 标的池、特征工程、可执行标签、透明回测、样本外验证、成本压力测试和自动复盘。

**第一阶段不接券商，不持有真实资金密钥，不追求高频交易。**

### 快速开始

```bash
# 1. 克隆仓库
git clone <repo-url> etf-quant-lab
cd etf-quant-lab

# 2. 快速启动（安装依赖 + 运行首个回测）
bash scripts/quickstart.sh

# 3. 或手动安装
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[all]"

# 4. 下载数据
python scripts/bootstrap_universe.py --category EQUITY_ETF

# 5. 运行回测
etf-lab run --strategy equal_weight --start 2024-01-01 --end 2024-12-31
```

### 架构

```
┌─────────────────────────────────────────────────┐
│  Own Domain Core (自有领域模型与数据契约)          │
│  ┌─────────┐  ┌──────────┐  ┌────────────────┐  │
│  │ Gate A  │→│ Gate B   │→│ Native Engine  │  │
│  │ 数据层  │  │ 研究层   │  │ 透明回测      │  │
│  └─────────┘  └──────────┘  └────────────────┘  │
│       ↓             ↓               ↓           │
│  ┌──────────────────────────────────────────┐   │
│  │        Adapter Layer (适配器层)           │   │
│  │  AKShare │ Tushare │ Qlib │ vn.py │ ...   │   │
│  └──────────────────────────────────────────┘   │
└─────────────────────────────────────────────────┘
```

### 分层 Gate 体系

| Gate | 层级 | 职责 | 状态 |
|------|------|------|------|
| Gate A | 数据层 | Bitemporal、SnapshotBundle、数据质量门禁 | ✅ 已实现 |
| Gate B | 研究层 | FeatureAvailability、PIT 截面、模型验证 | ✅ 已实现 |
| Native Engine | 回测层 | 透明回测、成交审计、费用/滑点 | ✅ 已实现 |
| Paper | 执行层 | 模拟账户、信号审批、Kill Switch | 未来 |

### 项目结构

```
etf-quant-lab/
├── configs/          # YAML 配置
│   ├── contracts/    #   数据契约 (bitemporal, snapshot_bundle, ...)
│   ├── stop_conditions/  # 系统 STOP 条件
│   └── instruments/  #   ETF 微观结构配置
├── src/etf_quant_lab/  # 核心代码
│   ├── domain/       #   领域模型
│   ├── storage/      #   数据存储与血缘
│   ├── providers/    #   数据源适配器
│   ├── features/     #   因子与特征工程
│   ├── strategies/   #   策略库
│   ├── backtest/     #   回测引擎
│   └── reporting/    #   报告生成
├── scripts/          # 运维脚本
│   ├── quickstart.sh
│   ├── provider_health.py
│   └── bootstrap_universe.py
├── tests/            # 测试
├── docs/             # 文档
│   ├── v6.3.4_补充建议_基于PM审阅.md
│   └── ETF_Quant_Lab_技术方案书_v6.3.4.docx
├── data/             # 数据（不提交 Git）
├── artifacts/        # 模型、报告、证据包
└── pyproject.toml    # 项目配置
```

### 文档

- [完整技术方案书 (v6.3.4)](docs/ETF_Quant_Lab_A股ETF周频轮动平台技术方案书_v6.3.4_时序一致性会计边界与证据链加固版.docx)
- [PM 审阅补充建议](docs/v6.3.4_补充建议_基于PM审阅.md)

### 技术栈

- **语言**: Python 3.11+
- **数据**: Parquet (Canonical), DuckDB (查询)
- **数据源**: AKShare (Tier 1), Tushare (Tier 2)
- **可选**: Qlib, MLflow, LightGBM, FastAPI

### 当前状态

- 方案版本: v6.3.4（方案冻结）
- 代码版本: **v0.5.0**（Sprint 0-16 完成）
- Gate A + Gate B + 回测 + 信号 + Paper 全链路闭合
- 245 个单元测试，ruff 零 lint
- 12 只 ETF Universe（2 宽基 + 10 行业）
- 11 因子（ret/vol/ma_cross/rsi/bb/vol_regime...）
- 4 策略（等权/买入持有/动量Top-1/多因子）
- 4 数据源（AKShare/Tushare/LocalCSV + DuckDB）
- **不接券商，不持真实密钥，不自动下单**

### 重要声明

教育与研究用途。不是投资建议，不承诺收益。

### 许可证

MIT License
