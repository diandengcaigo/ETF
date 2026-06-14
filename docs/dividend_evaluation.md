# 分红数据评估报告

> 日期：2026-06-14
> Sprint 6.4 — 基于实测

## 测试结果

### AKShare 分红相关 API

| API 函数 | 数据量 | 字段 | 评估 |
|----------|--------|------|------|
| `fund_etf_dividend_sina()` | 18 条（全市场汇总） | 日期、累计分红 | ❌ 只有累计值，无 per-event 明细 |
| `fund_announcement_dividend_em()` | 15 条 | 基金代码、公告标题、公告日期 | ❌ 只有公告元数据，无分红金额 |
| `fund_etf_fhsp_em()` | 不存在 | — | ❌ 函数不存在 |

### 结论

**AKShare 不支持 ETF 的逐笔分红事件（ex_date / pay_date / amount_per_share）数据。**

基金分红 API 仅返回累计分红数字或公告标题，缺少 PIT Total Return 所需的关键字段：
- `ex_date`：除权除息日
- `pay_date`：实际支付日  
- `amount_per_share`：每份分红金额

## 决策

**触发 D9 决策：人工 CSV 维护分红事件。**

### 操作步骤

1. 从基金公司官网或东方财富手动收集目标 ETF 的分红历史
2. 按模板填入 `data/curated/dividends/manual.csv`
3. 首次覆盖：SH.510300（沪深300ETF）+ SH.510050（上证50ETF）

### CSV 模板

```csv
symbol,ex_date,pay_date,amount_per_share,source
SH.510300,2024-01-15,2024-01-20,0.050,manual
SH.510050,2024-06-15,2024-06-20,0.035,manual
```

### 后续改进

- v0.3.0 可考虑爬取东方财富网页端的分红明细
- Tushare Pro 会员有 `fund_dividend` 接口（需付费）
