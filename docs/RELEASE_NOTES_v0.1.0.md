# ETF Quant Lab v0.1.0 发布说明

> 日期：2026-06-14
> 从 v6.3.4 方案冻结进入代码迭代

## 完成内容

### Sprint 0 — 基础设施
- Python 3.11 开发环境（uv + ruff + mypy + pytest）
- 16 个模块 `__init__.py`，完整 import 链路
- InstrumentSpec（Pydantic v2，33 字段含 ETF 微观结构）
- AKShare Provider（health_check / fetch_instruments / fetch_daily_bars）

### Sprint 1 — Gate A 数据 PIT 闭环
- TradingCalendar（AKShare + Parquet 缓存 + 回退）
- BitemporalContract（双时态记录 + PIT 查询 + 未来观察拒绝）
- RawSnapshotStore（不可变快照 + Pandera Schema 校验 + 增量 diff）
- SnapshotBundle（6 组件 + FAIL_CLOSED + 确定性 hash）
- PITTotalReturn（仅使用 as_of 前已知的分红事件复权）
- VintageView + Gate A 证据（4 类报告）

### Sprint 2 — 回测会计闭环
- NativeBacktestEngine（逐日事件循环）
- SettlementPolicy（T+1、FAIL_CLOSED、费用预留）
- 整手买入 / 碎股卖出 / 确定性排序（4 级 tie-break）
- 3 个基线策略：等权 / 买入持有 / 现金
- 交易审计 + 会计恒等式验证

### Sprint 3 — Gate B 特征 PIT 闭环
- FeatureAvailabilityContract v1（4 合约 + 未来泄漏检测）
- 4 因子：ret_1w / ret_4w / vol_4w / cross_section_rank_ret4w
- PITCrossSection（Universe 门控 + 退市排除）
- Gate B 证据（可用性 / 截面 / 覆盖率报告）

### Sprint 4 — 信号与策略
- SignalContract v3 + SignalValidator（序列 / 过期 / bundle 校验）
- MomentumTopKStrategy（周频轮动，top_k 选择）
- StrategyComparison + HTML 报告 + Rank IC（纯 numpy）
- 假设检验框架 v0.1（H1-H4，待 Universe 扩展）

### Sprint 5 — 补齐收尾
- LineageDAG（上游 → 下游血缘追踪）
- STOP 条件引擎（加载 configs/stop_conditions/）
- 双视图报告（AS_KNOWN_THEN vs LATEST_RESTATED）
- 补充测试（跨年边界、停牌日、除权日）

## 技术决策记录（ADR）

| # | 决策点 | 结论 |
|---|--------|------|
| D1 | Provider 策略 | AKShare 单源，Tushare Sprint 5 补充 |
| D2 | DuckDB | 只建 View，不建 Catalog 表 |
| D3 | 回测引擎 | 纯 Python 事件循环（逐日驱动） |
| D4 | 策略配置 | Python 类定义逻辑 + YAML 传入参数 |
| D5 | Universe | SH.510300 + SH.510050 首批 |
| D6 | 现金收益率 | 首版设为 0 |
| D7 | Qlib | optional extra（[research] group） |
| D8 | MLflow | 本地文件模式 |

## 测试覆盖

- **175 个单元测试**（199 含网络标记），ruff 零 lint
- 覆盖：Domain / Provider / Storage / Backtest / Features / Strategies / Risk / Reporting

## 已知限制

- AKShare 免费 API 偶发网络断连（RemoteDisconnected）
- 首批 Universe 仅 2 只宽基 ETF，行业 ETF 待扩展
- 分红数据需人工 CSV 补充（AKShare 分红数据不完整）
- Paper 执行层未实现（不接券商）

## 下一步（v0.2.0）

- 扩展 Universe 至 10+ 只 ETF（含行业 ETF）
- 跑完整 3 年回测窗口
- 实证检验 H1-H4 假设
- 接入 Tushare Tier 2 数据源
