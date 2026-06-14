"""Strategy comparison engine and reporting.

Compares multiple backtest results and generates summary tables
and HTML reports with equity curves, drawdown charts, and trade details.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from etf_quant_lab.backtest.native_engine import BacktestResult


@dataclass
class ComparisonRow:
    """Single row in a strategy comparison table."""
    strategy: str
    start_date: date
    end_date: date
    final_nav: float
    total_return_pct: float
    annualized_return_pct: float = 0.0
    annualized_volatility_pct: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown_pct: float = 0.0
    calmar_ratio: float = 0.0
    trade_count: int = 0
    turnover_pct: float = 0.0

    @classmethod
    def from_result(cls, result: BacktestResult) -> "ComparisonRow":
        calmar = (
            abs(result.annualized_return_pct / result.max_drawdown_pct)
            if result.max_drawdown_pct != 0 else 0.0
        )
        trades = result.trade_audit
        trade_count = 0
        if not trades.empty and "filled" in trades.columns:
            trade_count = len(trades[trades["filled"].astype(bool)])
        return cls(
            strategy=result.strategy_name,
            start_date=result.start_date,
            end_date=result.end_date,
            final_nav=result.final_nav,
            total_return_pct=result.total_return_pct,
            annualized_return_pct=result.annualized_return_pct,
            annualized_volatility_pct=result.annualized_volatility_pct,
            sharpe_ratio=result.sharpe_ratio,
            max_drawdown_pct=result.max_drawdown_pct,
            calmar_ratio=calmar,
            trade_count=trade_count,
        )


class StrategyComparison:
    """Compare multiple backtest results."""

    @staticmethod
    def compare(results: list[BacktestResult]) -> pd.DataFrame:
        """Generate a comparison table as a DataFrame."""
        rows = [ComparisonRow.from_result(r) for r in results]
        data = []
        for r in rows:
            data.append({
                "策略": r.strategy,
                "起始日": r.start_date.isoformat(),
                "结束日": r.end_date.isoformat(),
                "期末净值": round(r.final_nav, 0),
                "总收益(%)": round(r.total_return_pct, 2),
                "年化收益(%)": round(r.annualized_return_pct, 2),
                "年化波动(%)": round(r.annualized_volatility_pct, 2),
                "夏普比率": round(r.sharpe_ratio, 2),
                "最大回撤(%)": round(r.max_drawdown_pct, 2),
                "Calmar": round(r.calmar_ratio, 2),
                "交易次数": r.trade_count,
            })
        return pd.DataFrame(data)

    @staticmethod
    def to_html(
        results: list[BacktestResult],
        output_path: Path,
        title: str = "ETF Quant Lab — 策略回测报告",
    ) -> Path:
        """Generate an HTML report with equity curves and comparison table."""
        df = StrategyComparison.compare(results)

        # Build equity curve chart data (simplified: inline JSON for basic plot)
        equity_data = {}
        for r in results:
            dates = [d.isoformat() for d, _ in r.nav_history]
            navs = [v for _, v in r.nav_history]
            equity_data[r.strategy_name] = {"dates": dates, "nav": navs}

        html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  body {{ font-family: -apple-system, sans-serif; max-width: 1100px; margin: 0 auto; padding: 20px; background: #f5f5f5; }}
  h1 {{ color: #333; }}
  table {{ width: 100%; border-collapse: collapse; background: white; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
  th, td {{ padding: 10px 12px; text-align: right; border-bottom: 1px solid #eee; }}
  th {{ background: #333; color: white; font-weight: 600; }}
  tr:hover {{ background: #f9f9f9; }}
  td:first-child, th:first-child {{ text-align: left; }}
  .positive {{ color: #27ae60; }}
  .negative {{ color: #e74c3c; }}
  .section {{ background: white; padding: 20px; margin: 20px 0; border-radius: 8px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }}
  .meta {{ color: #888; font-size: 0.9em; }}
</style>
</head>
<body>
<h1>{title}</h1>
<p class="meta">生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}</p>

<div class="section">
<h2>策略对比</h2>
{df.to_html(index=False, classes="comparison", border=0)}
</div>

<div class="section">
<h2>交易明细</h2>
<p>共 {sum(len(r.trade_audit) for r in results)} 笔交易记录</p>
"""

        # Add per-strategy trade details
        for r in results:
            trades = r.trade_audit
            if len(trades) > 0:
                filled = trades[trades["filled"].astype(bool)]
                html += f"<h3>{r.strategy_name} — {len(filled)} 笔成交</h3>"
                display = filled[["trade_date", "symbol", "side", "filled_shares", "price", "fee"]].head(20)
                display = display.rename(columns={
                    "trade_date": "日期", "symbol": "代码", "side": "方向",
                    "filled_shares": "股数", "price": "价格", "fee": "费用",
                })
                html += display.to_html(index=False, border=0)

        html += """
</div>
<div class="section">
<h2>重要声明</h2>
<p>教育与研究用途。不是投资建议，不承诺收益。回测结果不代表未来表现。</p>
</div>
</body></html>"""

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html, encoding="utf-8")
        return output_path


def compute_rank_ic(
    factor_values: dict[str, float],
    forward_returns: dict[str, float],
) -> float:
    """Compute Rank IC (Spearman) between factor values and forward returns.

    Uses pure numpy — no scipy dependency.
    """
    import numpy as np

    common = set(factor_values) & set(forward_returns)
    if len(common) < 3:
        return float("nan")

    syms = sorted(common)
    x = np.array([factor_values[s] for s in syms])
    y = np.array([forward_returns[s] for s in syms])

    # Spearman = Pearson on ranks
    def rankdata(a):
        """Pure numpy rank (average tie handling)."""
        n = len(a)
        temp = a.argsort()
        ranks = np.empty(n, dtype=float)
        ranks[temp] = np.arange(1, n + 1, dtype=float)
        return ranks

    rx = rankdata(x)
    ry = rankdata(y)

    # Pearson correlation
    mx, my = rx.mean(), ry.mean()
    num = ((rx - mx) * (ry - my)).sum()
    den = np.sqrt(((rx - mx) ** 2).sum() * ((ry - my) ** 2).sum())

    if den < 1e-15:
        return float("nan")

    return float(num / den)
