# ETF Quant Lab — v0.2.0 执行计划

> 基于 v0.1.0 审计报告未完成项
> 日期：2026-06-14
> 总工期预估：4 周

---

## 优先级分级

```
P0 — 必须修复（阻断使用）
P1 — 显著提升可信度
P2 — 锦上添花
```

---

## Sprint 6：CLI + 韧性（第 1-2 周）

> 目标：`etf-lab` 命令行可用，AKShare 不再一断就死

### Step 6.1 — CLI 入口（2h）

- [ ] 实现 `src/etf_quant_lab/cli.py`，注册到 `pyproject.toml` 的 `etf-lab` 命令
- [ ] 子命令：
  ```
  etf-lab run --strategy equal_weight --start 2024-01-01 --end 2024-12-31
  etf-lab compare --strategies momentum_top1,equal_weight,cash
  etf-lab validate --gate gate_a_fullpass
  etf-lab fetch --symbols SH.510300 --start 2020-01-01 --end 2025-12-31
  etf-lab report --output artifacts/reports/report.html
  ```
- [ ] 验证：`pip install -e .` 后 `etf-lab --help` 输出正常

### Step 6.2 — AKShare Retry + 超时（1.5h）

- [ ] 在 `AkshareProvider` 加指数退避 retry（最多 3 次，间隔 2s/4s/8s）
- [ ] 超时从 15s 提到 30s
- [ ] 记录 `consecutive_failures` 供 STOP 条件使用
- [ ] 验证：连续 3 次失败后优雅降级（不崩）

### Step 6.3 — Provider Health 集成到 STOP 引擎（1h）

- [ ] D-HALT-01 接入：`provider_health.py` 检测到连续 3 天不可用 → `STOPEngine` 触发
- [ ] D-HALT-05 接入：交易日历与交易所比对
- [ ] 验证：模拟 3 天不可用 → STOP 触发 → 阻断信号

### Step 6.4 — 分红数据评估（1.5h）

- [ ] 调用 AKShare 分红 API（`ak.stock_fhps_em` 或类似），检查 SH.510300/510050 的 DistributionEvent
- [ ] 判断字段完整性：ex_date / pay_date / amount_per_share
- [ ] 结论写入 `docs/dividend_evaluation.md`
- [ ] 如不可用 → 创建 `data/curated/dividends/manual.csv` 模板

**Sprint 6 验收标准：**
```bash
etf-lab --help                           # CLI 可用
etf-lab fetch --symbols SH.510300 --start 2024-01-01 --end 2024-06-30  # 数据获取（含 retry）
etf-lab run --strategy equal_weight       # 回测可跑
```

---

## Sprint 7：Universe 扩展 + Tushare（第 3 周）

> 目标：行业 ETF 加入 Universe，Tushare 备用数据源就绪

### Step 7.1 — Universe 扩展（2h）

- [ ] 从 AKShare 筛选 10+ 只行业 ETF
  - 目标：覆盖主要赛道（科技/消费/医药/金融/新能源/军工）
  - 写入 `configs/instruments/industry_etf_v1.yaml`
- [ ] 更新 `bootstrap_universe.py` 支持行业分类
- [ ] 验证：10+ 只 ETF 的历史日线可获取

### Step 7.2 — Tushare Provider（2h）

- [ ] 实现 `providers/tushare.py`：TushareProvider
  - `health_check()` — Token 验证
  - `fetch_daily_bars(symbol, start, end)` — 日线（需 token）
  - 符号映射：SH.510300 → 510300.SH
- [ ] 写入 `.env.example`（不泄露真实 Token）
- [ ] 验证：有 Token 时可获取数据，无 Token 时优雅降级

### Step 7.3 — 动量策略实证检验（3h）

- [ ] 用扩展后的 Universe 跑动量 Top-1 策略（3 年窗口：2022-2025）
- [ ] 计算 ret_4w 的 Rank IC 序列
- [ ] 对比宽基 vs 行业 ETF 的截面离散度
- [ ] 写入 `docs/hypothesis_check_v0.2.md`

**Sprint 7 验收标准：**
```bash
etf-lab run --strategy momentum_top1 --start 2022-01-01 --end 2025-12-31
# 输出年化收益/夏普/最大回撤/换手率
```

---

## Sprint 8：补齐 + v0.2.0 发布（第 4 周）

> 目标：P2 项收尾，标记 v0.2.0

### Step 8.1 — Trusted Clock（1h）

- [ ] 实现 `paper/trusted_clock.py`
  - 单机用 `datetime.now()` + 校验（系统时间漂移 < 5s 放行）
  - 记录每次信号生成的 clock_source

### Step 8.2 — 策略配置 YAML（1h）

- [ ] 创建 `configs/strategies/momentum_top1_v1.yaml`
- [ ] 创建 `configs/strategies/equal_weight_v1.yaml`
- [ ] `etf-lab run` 支持 `--config` 参数

### Step 8.3 — 文档 + 报告截图（2h）

- [ ] README 加入运行截图
- [ ] 更新 ADR（新增 Tushare / Retry / Trusted Clock 决策）
- [ ] 最终验收：完整测试套件 + 全新环境安装

### Step 8.4 — v0.2.0 发布（1h）

- [ ] 更新 pyproject.toml version → 0.2.0
- [ ] 撰写 `RELEASE_NOTES_v0.2.0.md`
- [ ] 标记 Git tag：`v0.2.0`

**Sprint 8 验收标准：**
```bash
pytest tests/ -v -m "not network"        # 全绿
ruff check src/                           # 零错误
pip install -e .                          # 全新安装
etf-lab --help                            # CLI 完整
```

---

## 关键依赖链

```
S6 (CLI + Retry)
 ├── S7 (Universe + Tushare) ← 需要 CLI 来跑回测
 └── S8 (补齐 + 发布)       ← 依赖 S6+S7
```

---

## 风险与缓解

| 风险 | 概率 | 缓解 |
|------|------|------|
| AKShare 行业 ETF 数据不全 | 中 | 先用宽基跑实证，行业 ETF 按需补充 |
| Tushare Token 未注册 | 中 | Provider 优雅降级，无 Token 也不阻断 |
| 动量 Rank IC 不显著 | 中 | 不是 bug 是发现，写入报告 |
| 只 2 只 ETF 截面无意义 | 高 | S7 必须扩展至 10+ 才能实证 |
