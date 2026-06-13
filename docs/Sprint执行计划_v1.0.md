# ETF Quant Lab — Sprint 执行计划 v1.0

> 基于方案书 v6.3.4 + PM 审阅补充建议
> 日期：2026-06-13
> 每 Sprint 预估按 8-10h/周计算
> 总工期预估：10 周（约 2.5 个月，含 ~25% 缓冲）

---

## 技术决策速查（已确认）

| # | 决策点 | 结论 |
|---|--------|------|
| D1 | Provider 策略 | Sprint 1 只接 AKShare 单源，Tushare 在 Sprint 5 补充 |
| D2 | DuckDB 使用方式 | 只建 View，不建 Catalog 表 |
| D3 | 回测引擎 | 纯 Python 事件循环（逐日驱动） |
| D4 | 策略配置 | Python 类定义逻辑 + YAML 传入参数（A+B 混合） |
| D5 | Universe 首批 | SH.510300（沪深300ETF）+ SH.510050（上证50ETF） |
| D6 | 现金收益率 | 首版设为 0 |
| D7 | Qlib | optional extra（`[research]` group） |
| D8 | MLflow | 本地文件模式 |
| D9 | 分红数据 | Sprint 1 实测后定（大概率人工 CSV 补充） |

---

## Sprint 0：基础设施（第 1 周）

> 对应：方案书 WP0 工程骨架 + 补充建议 quickstart / provider_health / bootstrap_universe
> 目标：仓库可开发、可测试、Provider 能连通

### Step 0.1 — 仓库初始化与开发环境（1.5h）

- [ ] 确认 pyproject.toml 可安装：`pip install -e ".[dev]"`
- [ ] 确认 ruff + mypy 配置生效
- [ ] 确认 pytest 跑通：`pytest tests/ -v`
- [ ] 确认 .gitignore 生效（data/、artifacts/、.env 不提交）
- [ ] git init + 首次 commit

### Step 0.2 — 模块骨架与 import 链路（1.5h）

- [ ] 为每个 src/etf_quant_lab/ 子目录创建 `__init__.py`
- [ ] 确认 `from etf_quant_lab.domain import InstrumentSpec` 不报错
- [ ] 确认 `from etf_quant_lab.providers import MarketDataProvider` 不报错
- [ ] 确认 `from etf_quant_lab.backtest import NativeBacktestEngine` 不报错

### Step 0.3 — 首个 Domain 对象：InstrumentSpec（2h）

- [ ] 实现 `domain/models.py`：InstrumentSpec（Pydantic v2）
- [ ] 字段：原方案书字段 + 补充建议的 ETF 微观结构字段
- [ ] 非法值校验：lot_size ≤ 0 拒绝、active_to < active_from 拒绝
- [ ] 序列化/反序列化往返测试
- [ ] 使用 configs/instruments/equity_etf_microstructure.yaml 加载 SH.510300 和 SH.510050 配置

### Step 0.4 — AKShare Provider 骨架（2h）

- [ ] 实现 `providers/protocol.py`：MarketDataProvider Protocol
- [ ] 实现 `providers/akshare.py`：AkshareProvider
  - `health_check()` — 连通性检测
  - `fetch_instruments(as_of)` — 获取 ETF 列表
  - `fetch_daily_bars(symbol, start, end)` — 获取日线
- [ ] 验证：手工调用 `fetch_daily_bars("SH.510300", "2024-01-01", "2024-06-30")` 能返回数据
- [ ] 记录 AKShare 返回的原始字段 → 标准化字段的映射关系（用于后续字段契约）

### Step 0.5 — 基础设施收尾（1h）

- [ ] 跑通 `scripts/quickstart.sh`（验证一键安装流程）
- [ ] 跑通 `scripts/provider_health.py`
- [ ] 跑通 `scripts/bootstrap_universe.py --category EQUITY_ETF`
- [ ] Sprint 0 验收清单通过

**Sprint 0 验收标准**：
```bash
pytest tests/ -v                           # 全部通过
ruff check src/                            # 零错误
python -c "from etf_quant_lab.domain import InstrumentSpec"  # 成功
python -c "from etf_quant_lab.providers.akshare import AkshareProvider"  # 成功
python scripts/provider_health.py          # ✅ AKShare 可用
```

---

## Sprint 1：数据 PIT 闭环（第 2-3 周）

> 对应 Patch：19 (Bitemporal) + 20 (SnapshotBundle) + 22 (PIT Total Return)
> 目标：数据从 AKShare 抓取 → Normalize → Bitemporal 标记 → SnapshotBundle 发布 → PIT Total Return 计算
> 里程碑意义：**Gate A 可信数据闭环首次贯通**

### Step 1.1 — 交易日历（2h）

- [ ] 实现 `domain/calendar.py`：TradingCalendar
  - 加载 2020-2026 年 SSE/SZSE 交易日 CSV
  - `shift_trade_days(date, n)` — 交易日位移
  - `is_trade_date(date)` — 判断
- [ ] 测试：覆盖春节、国庆、周末、连续休市边界

### Step 1.2 — Bitemporal Contract（3h）

- [ ] 实现 `domain/bitemporal.py`：BitemporalRecord
  - 字段：valid_from, valid_to, observed_at, ingested_at, published_at, source_snapshot_id, record_hash
  - 查询规则：valid_from ≤ business_time < valid_to AND observed_at ≤ as_of_system_time
- [ ] 对 Instrument Master 应用 Bitemporal：
  - 例如：某 ETF 基准指数 6/1 变更，但平台 6/3 才观察到
  - 6/2 的 as_of 查询不应看到这个变更
- [ ] 单元测试：未来 observed_at 的记录被 REJECT

### Step 1.3 — Raw Snapshot + Normalize（3h）

- [ ] 实现 `storage/raw_store.py`：RawSnapshotStore
  - 抓取数据写入 `data/raw/{provider}/{snapshot_id}/{entity}/{symbol}.parquet`
  - 只追加，不覆盖
  - 每次抓取记录 fetched_at、source_url、response_hash
- [ ] 实现 `storage/normalizer.py`：StandardNormalizer
  - AKShare 字段 → 平台标准字段（symbol, trade_date, OHLC, volume, available_at）
  - Schema 校验（Pandera DataFrameSchema）
  - 增量抓取 + 重叠区间 diff（旧快照 vs 新响应）
- [ ] 端到端跑通：AKShare → Raw → Normalized → 写入 Parquet
- [ ] 目标：SH.510300 + SH.510050 的完整历史日线入库
- [ ] **评估 AKShare 分红数据质量**：检查 DistributionEvent 字段是否齐全、pay_date 是否可信
  - 如果 AKShare 分红数据不全或缺失 → 决策 D9 触发，改为人工 CSV 维护分红事件

### Step 1.4 — SnapshotBundle + Watermark（3h）

- [ ] 实现 `storage/snapshot_bundle.py`：SnapshotBundle
  - 六个必需组件：DAILY_BARS, TRADING_CALENDAR, INSTRUMENT_MASTER, CORPORATE_ACTIONS, UNIVERSE_SNAPSHOT, EFFECTIVE_CONFIG
  - publish_rule: ALL_REQUIRED_COMPONENTS_AT_OR_BEFORE_WATERMARK
  - mixed_vintage_policy: 硬阻断（FAIL_CLOSED）
  - bundle_hash: sha256 (所有组件的哈希)
- [ ] 发布流程：
  1. 收集所有组件的最新发布版本
  2. 检查 watermark（所有组件的 available_at ≤ as_of）
  3. 生成 bundle_id + bundle_hash
  4. 写入 bundle manifest
- [ ] 测试：缺少任何一个组件时发布失败
- [ ] 测试：混合不同批次（vintage）数据时 硬阻断（FAIL_CLOSED）

### Step 1.5 — PIT Total Return（2h）

- [ ] 实现 `actions/total_return_builder.py`
  - 输入：RAW close_price + DistributionEvent（分红事件）
  - 输出：close_total_return_pit
  - 不复权于 future 事件（事后复权的反向操作）
  - 记录 action_vintage_ids、重建规则版本和校验哈希
- [ ] 测试：同一 symbol 在不同 as_of 下查询，复权值应不同（新分红事件尚未 observed 时不参与复权）

### Step 1.6 — Vintage-aware 读取 + Gate A 证据（2h）

- [ ] 实现 `storage/vintage_view.py`：VintageView
  - `get_bars(symbol, as_of)` — 以 as_of 时刻的视角读取数据
- [ ] 生成首个 Gate A Evidence：
  - `bitemporal_consistency_report.json`
  - `snapshot_bundle_report.json`
  - `pit_total_return_reconciliation.json`（AS_KNOWN_THEN vs LATEST_RESTATED 差异）
- [ ] CLI 命令：`etf-lab validate --gate gate_a_fullpass`

**Sprint 1 验收标准**：
```bash
# 数据管线端到端
python -m etf_quant_lab.cli fetch --symbols SH.510300,SH.510050 --start 2020-01-01 --end 2025-12-31

# Bitemporal 查询：as_of=2024-03-01 不应看到 3/1 后的信息
python -m etf_quant_lab.cli validate --gate gate_a_bitemporal

# SnapshotBundle 发布：六组件不全则失败
python -m etf_quant_lab.cli publish-bundle --as-of 2025-06-30

# Gate A 证据包
ls artifacts/evidence/gate_a_fullpass/
# bitemporal_consistency_report.json
# snapshot_bundle_report.json
# pit_total_return_reconciliation.json
```

---

## Sprint 2：回测会计闭环（第 4-5 周）

> 对应 Patch：23 (SettlementPolicy + 整手/碎股) + 25 (部分成交 + 估值陈旧)
> 目标：等权策略跑出第一个回测结果，记账不出现负数现金
> 里程碑意义：**第一次看到回测曲线**

### Step 2.1 — 回测引擎骨架（3h）

- [ ] 实现 `backtest/native_engine.py`：NativeBacktestEngine
  - 逐交易日事件循环
  - 事件顺序（每日）：加载当日价格 → 计算信号 → 生成订单 → 撮合成交 → 更新持仓现金 → 记录审计
  - 状态对象：PortfolioState（cash, positions, nav_history）
- [ ] 测试：空仓一天后现金不变

### Step 2.2 — SettlementPolicy + 现金可用性（2h）

- [ ] 实现 `backtest/cash_availability.py`：
  - sell_proceeds: available_for_same_day_buy = False（首版保守）
  - dividend_cash: credit_on = pay_date
  - fee_reserve: enabled = True, reserve_mode = ESTIMATED_MAX_FEE
  - negative_cash_policy = 硬阻断（FAIL_CLOSED，现金不足则拒单）
- [ ] 测试：卖出后当日不可用卖出资金再买
- [ ] 测试：买入金额超过可用现金时 硬阻断

### Step 2.3 — 整手/碎股 + 确定性排序（2h）

- [ ] 实现 `backtest/lot_rounding.py`：
  - 买入：price × shares ≤ available_cash，shares = floor(cash / price / lot_size) × lot_size
  - 卖出：允许全部卖出（清理碎股）
- [ ] 实现 `backtest/allocation_determinism.py`：
  - tie-break: score desc → benchmark_priority → liquidity desc → symbol asc
  - 同分排序结果绝对确定
- [ ] 测试：多次运行同一参数，trade audit 完全一致

### Step 2.4 — 等权策略 + 首个回测（3h）

- [ ] 实现 `strategies/equal_weight.py`：
  - 每周调仓，均分资金到 Universe 中所有 ETF
  - 现金权重 ≈ 1/N，留出费用预留
- [ ] 实现 `strategies/buy_hold.py`：
  - 期初按 symbol 排序买入第一只 ETF，持有至期末（确定性选择）
- [ ] 实现 `strategies/cash.py`：
  - 全程持有现金（零收益基线）
- [ ] 跑出首个回测结果：
  ```bash
  python -m etf_quant_lab.cli run --strategy equal_weight --start 2024-01-01 --end 2025-06-30
  python -m etf_quant_lab.cli run --strategy buy_hold --start 2024-01-01 --end 2025-06-30
  python -m etf_quant_lab.cli run --strategy cash --start 2024-01-01 --end 2025-06-30
  ```

### Step 2.5 — 交易审计 + 对账（2h）

- [ ] 实现 `backtest/audit.py`：
  - 每笔订单记录：时间、方向、数量、价格、费用、成交状态、舍入原因
  - 每日持仓快照
  - 每日现金余额（含未结算）
- [ ] 实现对账检查：期初现金 + 净流入流出 = 期末现金（恒等式）
- [ ] 输出 `trade_audit.csv`（每笔成交一行）

**Sprint 2 验收标准**：
```bash
# 三个基线策略都能跑出结果
python -m etf_quant_lab.cli run --strategy equal_weight --start 2024-01-01 --end 2025-06-30

# 会计恒等式通过（对任意一天）
python -m etf_quant_lab.cli validate --gate accounting_identity

# 现金不出现负数
python -m etf_quant_lab.cli validate --gate accounting_no_negative_cash

# 确定性验证（两次运行 trade audit 完全一致）
python -m etf_quant_lab.cli run --strategy equal_weight --seed 42
python -m etf_quant_lab.cli run --strategy equal_weight --seed 42
diff artifacts/runs/<run_id_1>/trade_audit.csv artifacts/runs/<run_id_2>/trade_audit.csv  # 零差异
```

---

## Sprint 3：特征 PIT 闭环（第 6-7 周）

> 对应 Patch：26 (FeatureAvailabilityContract) + 27 (PIT Cross-section)
> 目标：首批因子在 PIT 约束下计算，截面变换不泄漏未来信息
> 里程碑意义：**Gate B 可信特征闭环**

### Step 3.1 — FeatureAvailabilityContract（2h）

- [ ] 实现 `features/availability.py`：
  - 每个特征必须声明：source_entity, source_field, max_lookback, publication_lag, asof_join_rule, fit_scope
  - 验证规则：source.available_at ≤ signal_as_of
- [ ] 加载 configs/features/availability_contract_v1.yaml

### Step 3.2 — 首批因子实现（3h）

- [ ] 实现 `features/registry.py`：特征注册中心
- [ ] 因子 1：`ret_1w` — 过去 1 周（5 个交易日）总回报
  - source: DAILY_BARS.close_total_return_pit
  - lookback: 5 个交易日
- [ ] 因子 2：`ret_4w` — 过去 4 周（20 个交易日）总回报
- [ ] 因子 3：`vol_4w` — 过去 4 周日收益的年化波动率
- [ ] 因子 4：`cross_section_rank_ret4w` — ret_4w 在横截面的分位数排名
- [ ] 每个因子附带 FeatureAvailabilityContract 校验

### Step 3.3 — PIT 截面变换（2h）

- [ ] 实现 `features/cross_section.py`：
  - 在 as_of 时刻可用的 Universe 内计算截面特征
  - 已退市/未上市的 ETF 不参与截面
  - 使用 SnapshotBundle 的 Universe
- [ ] 测试：as_of=2020-06-30 的截面不包含 2020-07-01 才上市的 ETF

### Step 3.4 — Gate B 证据（2h）

- [ ] 生成 Gate B Evidence：
  - `feature_availability_report.json`
  - `pit_cross_section_report.json`
- [ ] 实现缺失偏差分析基础版（统计每个特征在 Universe 中的覆盖率）
- [ ] CLI 命令：`etf-lab validate --gate gate_b`

**Sprint 3 验收标准**：
```bash
# 特征管线
python -m etf_quant_lab.cli features --feature-set equity_v1 --as-of 2025-06-30

# FeatureAvailability 校验
python -m etf_quant_lab.cli validate --gate gate_b_availability

# 截面变换无未来泄漏
python -m etf_quant_lab.cli validate --gate gate_b_cross_section
```

---

## Sprint 4：信号与策略（第 8-9 周）

> 对应 Patch：28 (Signal Supersession) + 29 (Trusted Clock)
> 目标：动量策略 vs 基准对比，信号不乱序
> 里程碑意义：**第一次看到策略超额收益（或没有——都很重要）**

### Step 4.1 — Signal Supersession（2h）

- [ ] 实现 `paper/signal_supersession.py`：
  - SignalContract v3：contract_id, sequence_no, generated_at, valid_until, supersedes_contract_id, bundle_id
  - consumer_rules: 拒绝 sequence_no ≤ 上一次、拒绝过期、拒绝 bundle 未验证
- [ ] 测试：旧 sequence_no 的信号被拒绝
- [ ] 测试：过期信号被拒绝

### Step 4.2 — 动量 Top-K 策略（3h）

- [ ] 实现 `strategies/momentum_topk.py`：
  - 参数：lookback_weeks=4, top_k=1（选动量最强的 1 只）
  - 每周五收盘后计算信号，下周一开盘执行
  - 过滤：不能买入当天停牌的 ETF
- [ ] 配置：`configs/strategies/momentum_top1_v1.yaml`
- [ ] 回测：
  ```bash
  python -m etf_quant_lab.cli run --strategy momentum_top1 --start 2024-01-01 --end 2025-06-30
  ```

### Step 4.3 — 策略对比 + 报告（3h）

- [ ] 实现 `etf-lab compare` 命令：
  - 输入：多个 run_id
  - 输出：对比表格（年化收益、年化波动、夏普、最大回撤、Calmar、换手率）
- [ ] 实现 `etf-lab report` 命令：
  - 生成 HTML 报告（单策略详情 + 多策略对比）
  - 包含：权益曲线、回撤曲线、年度收益表、交易明细
- [ ] 跑出首次完整对比：
  ```bash
  python -m etf_quant_lab.cli compare --runs momentum_top1,equal_weight,buy_hold,cash --start 2024-01-01 --end 2025-06-30
  ```

### Step 4.4 — 假设检验初判（2h）

- [ ] 基于回测结果，对照「补充一」的研究假设：
  - H1（动量效应）：ret_4w 对未来 1 周收益的 Rank IC 是多少？
  - H2（行业轮动 vs 宽基）：暂不可检验（首批 Universe 只有宽基 ETF）。待行业 ETF 加入 Universe 后再验证。
- [ ] 撰写 `docs/hypothesis_check_v0.1.md`：首个假设检验报告

**Sprint 4 验收标准**：
```bash
# 动量策略 vs 四个基准对比
python -m etf_quant_lab.cli compare --runs momentum_top1,equal_weight,buy_hold,cash

# 信号不乱序
python -m etf_quant_lab.cli validate --gate signal_sequence

# HTML 报告可浏览器打开
open artifacts/reports/momentum_top1_report.html
```

---

## Sprint 5：P1 补齐 + 收尾（第 10 周）

> 对应 Patch：21 (Lineage DAG P1 简化) + P2 项按需
> 目标：Lineage DAG 简化版、STOP 条件接入、文档更新
> 里程碑意义：**v0.1.0 可发布**

### Step 5.1 — Lineage DAG 简化版（2h）

- [ ] 实现 `storage/lineage_dag.py`：
  - 首版简化：记录上下游关系（parent_snapshot_id → child_artifact）
  - 不自动传播失效，只做告警
  - 在报告中展示数据血缘图
- [ ] 测试：上游快照被标记为 DIRTY 时，下游 artifact 在日志中出现警告

### Step 5.2 — STOP 条件接入（2h）

- [ ] 加载 configs/stop_conditions/ 三个配置文件
- [ ] 实现 P0 STOP 条件集（首版只做最关键的）：
  - D-HALT-01：AKShare 连续 3 天不可用 → 阻断
  - D-HALT-05：交易日历不一致 → 阻断
  - S-HALT-04：连续 4 周跑输现金 → 降级 Shadow
  - E-HALT-02：现金为负 → 硬阻断
- [ ] 每个 STOP 条件有独立的检查函数 + 告警输出

### Step 5.3 — 双视图报告 + 补充测试（2h）

- [ ] 实现 `reporting/vintage_disclosure.py`：
  - AS_KNOWN_THEN 报告（基于当时可用数据）
  - LATEST_RESTATED 报告（基于最新修订数据）
  - 差异超过阈值时标记警告
- [ ] 补充测试覆盖：
  - Bitemporal 边界测试（跨年、跨月）
  - 停牌日处理测试
  - 分红除权日处理测试

### Step 5.4 — 文档更新 + 里程碑发布（2h）

- [ ] 更新 README.md（加运行截图、更新状态）
- [ ] 撰写 v0.1.0 发布说明（Release Notes）
- [ ] 更新 ADR（记录已确认的 8 个技术决策）
- [ ] 标记 Git tag：`v0.1.0`
- [ ] `pip install -e .` 在全新环境中验证可安装

**Sprint 5 验收标准**：
```bash
# 完整测试套件
pytest tests/ -v --cov=src/etf_quant_lab

# 全新环境安装验证
python -m venv /tmp/test-venv && source /tmp/test-venv/bin/activate
pip install /path/to/etf-quant-lab
etf-lab --help
```

---

## 关键依赖链总览

```
S0 (基础设施)
 └── S1 (数据 PIT) ← 最关键的 Sprint，占 25% 工作量
      └── S2 (回测会计)
           └── S3 (特征 PIT)
                └── S4 (信号策略)
                     └── S5 (补齐收尾)
```

**不能跳过的 Sprint**：S1 和 S2 是地基。S1 不通过，后面所有回测结果都不能信任。

**可以合并的 Sprint**：S3 和 S4 如果可以连续两周投入较多时间，可以合并到一个周期。

---

## 风险与缓解

| 风险 | 概率 | 缓解 |
|------|------|------|
| AKShare 某 ETF 数据不完整 | 中 | Sprint 0 先探测 5 只 ETF，选数据最好的 2 只 |
| Bitemporal 实现复杂度超预期 | 中 | S1 只做日级精度，分钟级留未来 |
| 回测引擎 off-by-one bug | 中 | S2 必须与 Qlib 对照（如 Qlib 已安装） |
| 动量效应不显著（Rank IC ≈ 0） | 中 | **这不是 bug，是发现**。写入假设检验报告，不调参 |
| 做到一半想加功能 | 低 | 用 Sprint Plan 锁死范围，新想法写入 Backlog |

---

## 版本路线图

```
v6.3.4 (方案冻结) ──→ v0.1.0 (Sprint 0-5 完成) ──→ v0.2.0 (假设检验 + 更多 ETF)
                        当前目标                        未来
```

**重要**：版本号从 6.3.4 降为 0.1.0，标志从「方案迭代」进入「代码迭代」。
