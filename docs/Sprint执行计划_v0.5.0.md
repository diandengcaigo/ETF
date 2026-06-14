# ETF Quant Lab — v0.5.0 执行计划

> 基于 v0.4.0 剩余项
> 日期：2026-06-14
> 总工期预估：2 周

---

## 剩余项（唯一 P1 阻塞）

| 项目 | 优先级 | 说明 |
|------|--------|------|
| AKShare 真实数据回测 | **P1** | 持续离线，需替代方案 |
| 多因子组合策略 | P2 | 11 因子就绪，待组合 |
| 实盘券商对接 | P2 | 需券商 API |

---

## Sprint 15：替代数据源 + 多因子（第 1 周）

> 目标：绕过 AKShare 离线问题，跑出第一份真实数据回测

### Step 15.1 — 替代数据源（2h）

- [ ] 方案 A：手动下载 CSV（东方财富/同花顺导出）
- [ ] 方案 B：Tushare（需注册免费 Token，日均 500 次调用）
- [ ] 方案 C：BaoStock（免费，无需 Token，专注 A 股）
- [ ] 选择并接入：优先 **BaoStock**（免费 + 无 Token + A 股原生）
- [ ] 实现 `providers/baostock.py`
- [ ] 验证：12 ETF 日线可获取

### Step 15.2 — 真实数据首次回测（2h）

- [ ] 用新数据源拉取 12 ETF 完整日线（2020-2025）
- [ ] 走完整管线：Raw → Normalize → Parquet
- [ ] 跑 `empirical_report.py`（真实数据版）
- [ ] 输出真实 Rank IC + 对比表

### Step 15.3 — 多因子组合初探（1h）

- [ ] 实现 `strategies/multi_factor.py`
- [ ] 等权组合：ret_4w + vol_adj_ret_4w + ma_cross
- [ ] 对比：单因子 vs 多因子 Rank IC

**Sprint 15 验收：**
```bash
etf-lab run --strategy multi_factor --start 2022-01-01 --end 2025-12-31
# → 真实数据回测结果
```

---

## Sprint 16：发布 v0.5.0（第 2 周）

### Step 16.1 — 文档收尾（1h）

- [ ] 更新 README（BaoStock 接入说明 + 真实数据实证结论）
- [ ] 撰写 `RELEASE_NOTES_v0.5.0.md`

### Step 16.2 — v0.5.0 发布（1h）

- [ ] 版本号 → 0.5.0
- [ ] 全量测试
- [ ] Git tag `v0.5.0`

---

## 风险

| 风险 | 缓解 |
|------|------|
| BaoStock 也不可用 | 用 Tushare fallback |
| 两个都不可用 | 手工 CSV（最稳但最慢） |
| 真实数据动量效应不显著 | 诚实报告，不调参 |
