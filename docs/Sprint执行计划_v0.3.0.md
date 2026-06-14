# ETF Quant Lab — v0.3.0 执行计划

> 基于 v0.2.0 审计剩余项
> 日期：2026-06-14
> 总工期预估：3 周

---

## 优先级分级

```
P0 — 阻断使用（必须修）
P1 — 显著提升价值
P2 — 锦上添花
```

---

## Sprint 9：真实数据回测（第 1 周）

> 目标：用真实 AKShare 数据跑 3 年滚动窗口，产出第一份可信实证报告

### Step 9.1 — 数据管线端到端打通（2h）

- [ ] AKShare 在线时，拉取 12 只 ETF 的 2022-2025 完整日线
- [ ] 走完整管线：Raw → Normalize → Parquet 落盘
- [ ] 验证：每只 ETF 至少 700 个交易日
- [ ] 如 AKShare 持续断网 → 用合成数据先跑通流程，标记待替换

### Step 9.2 — 滚动窗口回测框架（2h）

- [ ] 实现 `backtest/walk_forward.py`：滚动窗口回测
  - 训练窗 2 年 → 测试窗 1 年 → 向前滚动
  - 每窗口记录：年化收益 / 夏普 / 最大回撤 / 换手率
- [ ] 3 年滚动窗口覆盖 2022-01 → 2025-12
- [ ] 输出滚动窗口汇总表

### Step 9.3 — 首次可信实证报告（2h）

- [ ] 跑动量 Top-1 vs 等权 vs 现金，3 年窗口
- [ ] 计算 ret_4w Rank IC 序列（滚动 12 周）
- [ ] 计算行业 vs 宽基截面离散度对比
- [ ] 写入 `docs/hypothesis_check_v0.3.md`（含真实数据）

**Sprint 9 验收标准：**
```bash
etf-lab compare --strategies momentum_top1,equal_weight,cash \
    --start 2022-01-01 --end 2025-12-31 \
    --symbols "$(cat configs/instruments/industry_etf_v1.yaml | grep symbol)"
# 输出：真实数据对比表 + HTML 报告
```

---

## Sprint 10：分红 + DuckDB（第 2 周）

> 目标：分红数据可用，DuckDB 加速查询

### Step 10.1 — 分红数据自动化（2h）

- [ ] 从东方财富网页爬取目标 ETF 分红历史
  - 或用 AKShare `fund_etf_dividend_sina` + 手动补全
- [ ] 填充 `data/curated/dividends/manual.csv`（至少 SH.510300 + SH.510050）
- [ ] 接入 PITTotalReturnBuilder：从 CSV 加载 DistributionEvent
- [ ] 验证：含分红的回测结果与不含分红的差异 < 2%

### Step 10.2 — DuckDB 集成（2h）

- [ ] 实现 `storage/duckdb_view.py`：DuckDBView
  - `CREATE VIEW daily_bars AS SELECT * FROM read_parquet('data/normalized/daily_bars/*.parquet')`
  - `get_bars(symbol, start, end)` 通过 DuckDB 查询
- [ ] 性能对比：DuckDB vs pandas.read_parquet (10 万行)
- [ ] 不建 Catalog 表，只建 View（遵循 D2 决策）

### Step 10.3 — CLI 配置参数（1h）

- [ ] `etf-lab run` 支持 `--config configs/strategies/momentum_top1_v1.yaml`
- [ ] `etf-lab run` 支持 `--universe configs/instruments/industry_etf_v1.yaml`
- [ ] YAML → 策略参数自动映射

**Sprint 10 验收标准：**
```bash
etf-lab run --config configs/strategies/momentum_top1_v1.yaml \
    --universe configs/instruments/industry_etf_v1.yaml \
    --start 2022-01-01 --end 2025-12-31
```

---

## Sprint 11：因子 + v0.3.0 发布（第 3 周）

> 目标：因子扩展，文档收尾，发布 v0.3.0

### Step 11.1 — 更多因子（2h）

- [ ] 因子 5：`vol_adj_ret_4w` — 波动率调整后的 4 周收益
- [ ] 因子 6：`turnover_4w` — 4 周换手率（流动性代理）
- [ ] 因子 7：`ma_cross_4w_12w` — 4 周/12 周均线交叉信号
- [ ] 更新 `FEATURE_CONTRACTS_V2`
- [ ] 因子与 Rank IC 对照表

### Step 11.2 — 实证报告更新（2h）

- [ ] 用扩展因子重跑回测
- [ ] 写入 `docs/hypothesis_check_v0.3.md`（最终版）
  - H1 动量效应：Rank IC 序列 + 统计检验
  - H2 行业轮动：截面离散度对比
  - H3 波动率过滤：夏普提升
  - H4 容量：冲击成本估算
- [ ] 失效条件检查（前 4 个假设的退出条件）

### Step 11.3 — v0.3.0 发布（2h）

- [ ] 更新 README（加真实数据回测截图）
- [ ] 撰写 `RELEASE_NOTES_v0.3.0.md`
- [ ] 更新 pyproject.toml → 0.3.0
- [ ] 最终验收：220+ 测试 + ruff clean + pip install 验证
- [ ] 标记 Git tag：`v0.3.0`

**Sprint 11 验收标准：**
```bash
pytest tests/ -v -m "not network"           # 全绿
ruff check src/                              # 零错误
etf-lab --version                            # v0.3.0
etf-lab run --config momentum_top1 --start 2022-01-01 --end 2025-12-31
```

---

## 关键依赖链

```
S9 (真实数据回测)
 ├── S10 (分红 + DuckDB + CLI config)  ← 可与 S9 并行
 └── S11 (因子 + 实证 + 发布)          ← 依赖 S9+S10
```

---

## 风险与缓解

| 风险 | 概率 | 缓解 |
|------|------|------|
| AKShare 持续断网 | **高** | S9 先用合成数据验证管线，等待网络恢复 |
| 分红数据爬取失败 | 中 | 手动填写前 5 年数据（~10 条记录） |
| 动量效应不显著 | 中 | 不是 bug 是发现，诚实写入报告 |
| DuckDB 性能不如预期 | 低 | 可降级为 pandas，不影响功能 |
