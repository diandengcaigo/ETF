# ETF Quant Lab v0.2.0 发布说明

> 日期：2026-06-14
> v0.1.0 → v0.2.0：CLI 可用、Universe 扩展、动量实证

## v0.2.0 新增（Sprint 6-8）

### CLI 命令行（Sprint 6）
- `etf-lab` 命令可用：`run` / `compare` / `validate` / `fetch` / `report`
- `pip install -e .` 后即用

### 韧性增强（Sprint 6）
- AKShare 指数退避 retry（3 次，2s/4s/8s）
- `consecutive_failures` 计数，接入 STOP 引擎
- Provider Health 集成 D-HALT-01 自动触发

### 分红评估（Sprint 6）
- 结论：AKShare 不支持 ETF 逐笔分红
- 人工 CSV 模板：`data/curated/dividends/manual.csv`

### Universe 扩展（Sprint 7）
- 从 2 只宽基扩展至 12 只 ETF（2 宽基 + 10 行业）
- 覆盖：科技、消费、医药、新能源、军工、金融、能源、红利
- 配置：`configs/instruments/industry_etf_v1.yaml`

### Tushare Provider（Sprint 7）
- TusharePro 数据源实现（无 Token 优雅降级）
- 符号映射：SH.510300 → 510300.SH

### 动量实证（Sprint 7）
- 合成数据全管道检验：动量 > 现金，Rank IC > 0.01
- 行业 ETF 截面离散度 > 宽基 ETF
- 3 策略对比管线就绪

### Trusted Clock（Sprint 8）
- 单调时钟 + 漂移检测（> 5s 告警）
- 审计记录：每次信号生成附带 clock_source

### 策略配置 YAML（Sprint 8）
- `configs/strategies/momentum_top1_v1.yaml`
- `configs/strategies/equal_weight_v1.yaml`

---

## v0.1.0 → v0.2.0 变化汇总

| 指标 | v0.1.0 | v0.2.0 | 变化 |
|------|--------|--------|------|
| 源码文件 | 23 | **26** | +3 |
| 测试数 | 175 | **220** | +45 |
| Universe | 2 ETFs | **12 ETFs** | +10 |
| Providers | AKShare | AKShare + Tushare | +1 |
| CLI | 无 | `etf-lab` | ✅ |
| Retry | 无 | 3次退避 | ✅ |
| 动量实证 | 无 | 全管道通过 | ✅ |

## 测试覆盖

- **220 个单元测试**（227 含网络标记），ruff 零 lint
- 26 个核心模块全覆盖
- 所有文档和配置文件验证通过

## 已知限制

- AKShare 免费 API 偶发网络断连（已有 retry 缓解）
- 分红数据需人工维护（`data/curated/dividends/manual.csv`）
- Paper 执行层未实现（不接券商）
- Tushare 需注册免费 Token

## 下一步（v0.3.0）

- 真实数据 3 年回测 + 滚动窗口
- 更多因子（波动率调整、市场状态）
- DuckDB 集成
- 分红数据爬取自动化
