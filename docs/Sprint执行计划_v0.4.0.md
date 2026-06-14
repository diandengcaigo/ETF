# ETF Quant Lab — v0.4.0 执行计划

> 基于 v0.3.0 审计剩余项
> 日期：2026-06-14
> 总工期预估：3 周

---

## 优先级分级

```
P1 — 显著提升可信度（必须做）
P2 — 锦上添花（按需）
```

---

## Sprint 12：真实数据实证（第 1 周）

> 目标：AKShare 真实数据跑通 3 年滚动回测，产出第一份真实数据实证报告

### Step 12.1 — AKShare 数据就绪（1h）

- [ ] 等待 AKShare 网络恢复，或切换备用数据源
- [ ] 拉取 12 ETF 完整日线（2020-2025）
- [ ] 通过 Raw → Normalize → Parquet 管线落盘
- [ ] 每只 ETF 验证 ≥ 700 交易日

### Step 12.2 — 滚动回测（2h）

- [ ] `WalkForwardBacktest` 跑 12 ETF 真实数据
- [ ] 3 策略对比：动量 Top-1 / 等权 / 现金
- [ ] 3 年窗口（2022-2025），训练 2 年 + 测试 1 年
- [ ] 输出 OOS 稳定性指标

### Step 12.3 — 实证报告（2h）

- [ ] ret_4w Rank IC 序列（真实数据）
- [ ] 行业 vs 宽基截面离散度
- [ ] H1-H4 最终检验结论
- [ ] 更新 `docs/hypothesis_check_v0.4.md`
- [ ] 对比报告 + HTML 输出

**Sprint 12 验收：**
```bash
etf-lab compare --strategies momentum_top1,equal_weight,cash \
    --universe configs/instruments/industry_etf_v1.yaml \
    --start 2022-01-01 --end 2025-12-31
# → 真实数据对比表 + HTML 报告
```

---

## Sprint 13：因子 + MLflow（第 2 周）

> 目标：因子扩展到 10+，实验追踪就绪

### Step 13.1 — 更多因子（2h）

- [ ] `momentum_12w` — 12 周动量
- [ ] `rsi_14` — 14 日 RSI
- [ ] `bb_position` — 布林带位置
- [ ] `volatility_regime` — 波动率区间（高/中/低）
- [ ] 因子总计：**7 → 11**
- [ ] 更新 `FEATURE_CONTRACTS_V3`

### Step 13.2 — MLflow 实验追踪（2h）

- [ ] 集成 MLflow 本地文件模式
- [ ] `etf-lab run` 自动记录参数和指标
- [ ] `mlflow ui` 可查看实验对比
- [ ] 对比表增加 MLflow run_id 列

### Step 13.3 — Qlib 对照（1h）

- [ ] 如 Qlib 已安装，跑一次对照回测
- [ ] 差异分析：权益曲线对比
- [ ] 差异 > 2% 时标记警告
- [ ] 如 Qlib 未安装，标记为 skip

**Sprint 13 验收：**
```bash
etf-lab run --strategy momentum_top1 --start 2022-01-01 --end 2025-12-31
# → MLflow 自动记录实验
mlflow ui  # 可查看对比
```

---

## Sprint 14：Paper 执行层 + v0.4.0 发布（第 3 周）

> 目标：模拟账户就绪，v0.4.0 发布

### Step 14.1 — Paper Account（2h）

- [ ] 实现 `paper/paper_account.py`
  - 模拟账户（独立于回测引擎）
  - 信号审批状态机：PENDING → APPROVED → EXECUTED
  - Kill Switch：NAV 回撤 > 15% → 停止
  - Shadow Mode：连续 4 周跑输 → 降级
- [ ] 对账规则：Paper NAV vs 回测 NAV

### Step 14.2 — 文档收尾（2h）

- [ ] 更新 README（真实数据截图 + 实证结论）
- [ ] 撰写 `RELEASE_NOTES_v0.4.0.md`
- [ ] 更新 ADR（记录 MLflow / Qlib / Paper 决策）
- [ ] 更新 `docs/hypothesis_check_v0.4.md`

### Step 14.3 — v0.4.0 发布（1h）

- [ ] 更新版本号 → 0.4.0
- [ ] 最终全量测试
- [ ] Git tag `v0.4.0`

---

## 关键依赖

```
S12 (真实数据) ← AKShare 网络依赖
  └── S13 (因子 + MLflow + Qlib) ← 可与 S12 部分并行
       └── S14 (Paper + 发布) ← 依赖 S12+S13
```

---

## 风险

| 风险 | 缓解 |
|------|------|
| AKShare 持续断网 | 用本地缓存或手动下载 CSV |
| 动量效应不显著 | 不是 bug，诚实报告 |
| Qlib 安装失败 | 跳过，不阻塞 |
