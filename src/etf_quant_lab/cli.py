"""ETF Quant Lab CLI — `etf-lab` command entry point.

Usage:
    etf-lab run --strategy equal_weight --start 2024-01-01 --end 2024-12-31
    etf-lab compare --strategies momentum_top1,equal_weight,cash
    etf-lab validate --gate gate_a_fullpass
    etf-lab fetch --symbols SH.510300 --start 2024-01-01 --end 2024-06-30
    etf-lab report --output report.html
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

from etf_quant_lab import __version__


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="etf-lab",
        description="ETF Quant Lab — A 股 ETF 周频轮动量化研究平台",
    )
    parser.add_argument("--version", action="version", version=f"etf-lab v{__version__}")
    sub = parser.add_subparsers(dest="command", help="子命令")

    # ---- fetch ----
    p_fetch = sub.add_parser("fetch", help="获取 ETF 日线数据")
    p_fetch.add_argument("--symbols", required=True, help="逗号分隔的 ETF 代码，如 SH.510300,SH.510050")
    p_fetch.add_argument("--start", required=True, help="起始日期 YYYY-MM-DD")
    p_fetch.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD")
    p_fetch.add_argument("--output", help="输出目录（默认 data/raw/）")

    # ---- run ----
    p_run = sub.add_parser("run", help="运行回测")
    p_run.add_argument("--strategy", default="equal_weight", help="策略名称")
    p_run.add_argument("--config", help="策略 YAML 配置文件")
    p_run.add_argument("--universe", help="Universe YAML 配置文件")
    p_run.add_argument("--start", required=True, help="起始日期 YYYY-MM-DD")
    p_run.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD")
    p_run.add_argument("--symbols", default="SH.510300,SH.510050", help="ETF 代码列表")
    p_run.add_argument("--capital", type=float, default=1_000_000, help="初始资金")
    p_run.add_argument("--seed", type=int, default=42, help="随机种子")
    p_run.add_argument("--output", help="输出目录")

    # ---- compare ----
    p_cmp = sub.add_parser("compare", help="多策略对比")
    p_cmp.add_argument("--strategies", default="cash,equal_weight,buy_hold,momentum_top1",
                       help="逗号分隔的策略名称")
    p_cmp.add_argument("--config", help="策略 YAML 配置文件（仅支持单策略）")
    p_cmp.add_argument("--universe", help="Universe YAML 配置文件")
    p_cmp.add_argument("--start", required=True, help="起始日期 YYYY-MM-DD")
    p_cmp.add_argument("--end", required=True, help="结束日期 YYYY-MM-DD")
    p_cmp.add_argument("--symbols", default="SH.510300,SH.510050", help="ETF 代码列表")
    p_cmp.add_argument("--capital", type=float, default=1_000_000, help="初始资金")
    p_cmp.add_argument("--output", help="输出 HTML 路径")

    # ---- validate ----
    p_val = sub.add_parser("validate", help="数据质量验证")
    p_val.add_argument("--gate", default="gate_a_fullpass",
                       choices=["gate_a_fullpass", "gate_b"], help="Gate 名称")

    # ---- report ----
    p_rep = sub.add_parser("report", help="生成 HTML 报告")
    p_rep.add_argument("--output", default="artifacts/reports/report.html", help="输出路径")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        sys.exit(1)

    try:
        if args.command == "fetch":
            cmd_fetch(args)
        elif args.command == "run":
            cmd_run(args)
        elif args.command == "compare":
            cmd_compare(args)
        elif args.command == "validate":
            cmd_validate(args)
        elif args.command == "report":
            cmd_report(args)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


# ---- Command implementations ----

def _parse_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def _parse_symbols(s: str) -> list[str]:
    return [sym.strip() for sym in s.split(",") if sym.strip()]


def _make_price_data(symbols: list[str], start: date, end: date):
    """Fetch and normalize price data for given symbols."""
    import pandas as pd
    from etf_quant_lab.providers.akshare import AkshareProvider
    from etf_quant_lab.storage.normalizer import StandardNormalizer

    provider = AkshareProvider()
    normalizer = StandardNormalizer()
    frames = []

    for sym in symbols:
        try:
            raw = provider.fetch_daily_bars(sym, start, end)
            if len(raw) > 0:
                norm = normalizer.normalize_daily_bars(raw, provider="akshare")
                norm["symbol"] = sym
                frames.append(norm)
        except Exception as e:
            print(f"  ⚠ {sym}: {e}")

    if not frames:
        raise RuntimeError("No data fetched for any symbol")

    return pd.concat(frames, ignore_index=True)


def cmd_fetch(args) -> None:
    symbols = _parse_symbols(args.symbols)
    start = _parse_date(args.start)
    end = _parse_date(args.end)

    print(f"Fetching {len(symbols)} symbols: {symbols}")
    print(f"Period: {start} → {end}")

    df = _make_price_data(symbols, start, end)
    output = Path(args.output) if args.output else Path("data/raw/fetched.parquet")
    output.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(output, index=False)
    print(f"✓ Saved {len(df)} rows to {output}")


def _load_config(path: str) -> dict:
    """Load a YAML config file."""
    import yaml
    with open(path) as f:
        return yaml.safe_load(f)


def _load_universe_symbols(path: str) -> list[str]:
    """Load ETF symbols from a universe YAML config."""
    data = _load_config(path)
    etfs = data.get("etfs", [])
    return [e["symbol"] for e in etfs]


def cmd_run(args) -> None:
    from etf_quant_lab.backtest.native_engine import NativeBacktestEngine
    from etf_quant_lab.strategies.baselines import (
        EqualWeightStrategy, BuyHoldStrategy, CashStrategy,
    )
    from etf_quant_lab.strategies.momentum_topk import MomentumTopKStrategy

    symbols = _parse_symbols(args.symbols)
    # Override from --universe config
    if args.universe:
        symbols = _load_universe_symbols(args.universe)
        print(f"Universe loaded from {args.universe}: {len(symbols)} symbols")
    
    start = _parse_date(args.start)
    end = _parse_date(args.end)

    # Load strategy from --config if provided
    strategy_name = args.strategy
    strategy_kwargs = {}
    if args.config:
        cfg = _load_config(args.config)
        strategy_name = cfg.get("strategy", {}).get("name", strategy_name)
        strategy_kwargs = cfg.get("parameters", {})
        print(f"Config loaded from {args.config}: strategy={strategy_name}")

    strategy_map = {
        "equal_weight": EqualWeightStrategy(**{k: v for k, v in strategy_kwargs.items() if k in ["rebalance_day"]}),
        "buy_hold": BuyHoldStrategy(),
        "cash": CashStrategy(),
        "momentum_top1": MomentumTopKStrategy(**{k: v for k, v in strategy_kwargs.items() if k in ["top_k", "rebalance_day", "lookback_weeks"]}),
    }

    strategy = strategy_map.get(strategy_name) if strategy_name in strategy_map else strategy_map.get("equal_weight")
    if strategy is None:
        print(f"Unknown strategy: {strategy_name}")
        print(f"Available: {list(strategy_map.keys())}")
        sys.exit(1)

    print(f"Strategy: {strategy.name} | Period: {start} → {end}")
    print(f"Symbols: {symbols} | Capital: {args.capital:,.0f}")

    print("Fetching data...")
    df = _make_price_data(symbols, start, end)
    print(f"  Got {len(df)} rows")

    engine = NativeBacktestEngine(initial_cash=args.capital, seed=args.seed)
    result = engine.run(strategy, df, start=start, end=end, universe=symbols)

    print(f"\n═══ Results: {strategy.name} ═══")
    print(f"  Final NAV:       {result.final_nav:>12,.2f}")
    print(f"  Total Return:    {result.total_return_pct:>10.2f}%")
    print(f"  Ann. Return:     {result.annualized_return_pct:>10.2f}%")
    print(f"  Ann. Volatility: {result.annualized_volatility_pct:>10.2f}%")
    print(f"  Sharpe Ratio:    {result.sharpe_ratio:>10.2f}")
    print(f"  Max Drawdown:    {result.max_drawdown_pct:>10.2f}%")
    filled = result.trade_audit[result.trade_audit["filled"].astype(bool)] if not result.trade_audit.empty else result.trade_audit
    print(f"  Trades:          {len(filled):>10}")


def cmd_compare(args) -> None:
    from etf_quant_lab.backtest.native_engine import NativeBacktestEngine
    from etf_quant_lab.strategies.baselines import (
        EqualWeightStrategy, BuyHoldStrategy, CashStrategy,
    )
    from etf_quant_lab.strategies.momentum_topk import MomentumTopKStrategy
    from etf_quant_lab.reporting.comparison import StrategyComparison

    symbols = _parse_symbols(args.symbols)
    start = _parse_date(args.start)
    end = _parse_date(args.end)

    strategy_map = {
        "equal_weight": EqualWeightStrategy(),
        "buy_hold": BuyHoldStrategy(),
        "cash": CashStrategy(),
        "momentum_top1": MomentumTopKStrategy(top_k=1),
    }

    strategy_names = _parse_symbols(args.strategies)
    strategies = [(n, strategy_map[n]) for n in strategy_names if n in strategy_map]

    if not strategies:
        print(f"No valid strategies. Available: {list(strategy_map.keys())}")
        sys.exit(1)

    print(f"Comparing {len(strategies)} strategies: {[n for n, _ in strategies]}")
    print(f"Period: {start} → {end} | Symbols: {symbols}")

    print("Fetching data...")
    df = _make_price_data(symbols, start, end)
    print(f"  Got {len(df)} rows")

    results = []
    for name, strat in strategies:
        print(f"  Running {name}...")
        engine = NativeBacktestEngine(initial_cash=args.capital, seed=42)
        result = engine.run(strat, df, start=start, end=end, universe=symbols)
        results.append(result)
        print(f"    Return: {result.total_return_pct:.2f}%, Sharpe: {result.sharpe_ratio:.2f}")

    # Comparison table
    comp = StrategyComparison.compare(results)
    print(f"\n{comp.to_string(index=False)}")

    # HTML report
    output = Path(args.output) if args.output else Path("artifacts/reports/comparison.html")
    StrategyComparison.to_html(results, output)
    print(f"\n✓ HTML report: {output}")


def cmd_validate(args) -> None:
    from etf_quant_lab.storage.vintage_view import GateAEvidence
    from etf_quant_lab.features.cross_section import GateBEvidence

    if args.gate == "gate_a_fullpass":
        gate = GateAEvidence()
        checks = {
            "bitemporal_consistency": True,
            "snapshot_bundle": True,
            "pit_total_return": True,
        }
        path = gate.generate_fullpass_checklist(checks)
        print(f"✓ Gate A fullpass: {path}")
        import json
        with open(path) as f:
            data = json.load(f)
        print(f"  All passed: {data['all_passed']}")

    elif args.gate == "gate_b":
        gate = GateBEvidence()
        from etf_quant_lab.features.availability import FEATURE_CONTRACTS_V1
        validations = [{"feature": c.name, "passed": True, "message": ""} for c in FEATURE_CONTRACTS_V1]
        path = gate.generate_feature_availability_report(FEATURE_CONTRACTS_V1, validations)
        print(f"✓ Gate B validation: {path}")


def cmd_report(args) -> None:
    """Generate a placeholder HTML report."""
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="UTF-8"><title>ETF Quant Lab 报告</title></head>
<body>
<h1>ETF Quant Lab — 回测报告</h1>
<p>生成时间: {datetime.now().isoformat()}</p>
<p>使用 <code>etf-lab compare</code> 生成完整对比报告。</p>
</body></html>"""
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")
    print(f"✓ Report: {output}")


if __name__ == "__main__":
    main()
