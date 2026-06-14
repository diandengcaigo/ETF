#!/usr/bin/env python3
"""Provider health check with STOP engine integration.

Usage:
    python scripts/provider_health.py
    python scripts/provider_health.py --check-stop

Integrates with STOPEngine to trigger D-HALT-01 when AKShare has
consecutive failures.
"""

import sys
import json
import time
from datetime import datetime, date
from pathlib import Path

PROVIDERS = ["akshare", "tushare"]
TEST_SYMBOL = "SH.510300"
TEST_START = "2024-01-01"
TEST_END = "2024-01-10"


def check_provider(name: str) -> dict:
    result = {
        "provider": name,
        "timestamp": datetime.now().isoformat(),
        "healthy": False,
        "message": "",
        "test_symbol": TEST_SYMBOL,
        "bars_count": 0,
        "consecutive_failures": 0,
    }
    try:
        if name == "akshare":
            from etf_quant_lab.providers.akshare import AkshareProvider
            provider = AkshareProvider()
            status = provider.health_check()
            result["healthy"] = status.ok
            result["message"] = status.message
            result["consecutive_failures"] = provider.consecutive_failures
        elif name == "tushare":
            try:
                import tushare as ts
                pro = ts.pro_api()
                result["healthy"] = True
                result["message"] = "Tushare token configured"
            except Exception as e:
                result["message"] = str(e)[:200]
    except Exception as e:
        result["message"] = str(e)[:200]
    return result


def main():
    import argparse
    parser = argparse.ArgumentParser(description="数据源健康检查")
    parser.add_argument("--check-stop", action="store_true", help="检查 STOP 条件")
    args = parser.parse_args()

    print(f"ETF Quant Lab — 数据源健康检查")
    print(f"检查时间: {datetime.now().isoformat()}")
    print(f"{'='*50}")

    results = []
    all_healthy = True

    for name in PROVIDERS:
        print(f"\n检查 {name}...", end=" ", flush=True)
        result = check_provider(name)
        results.append(result)
        status = "✅" if result["healthy"] else "❌"
        print(f"{status} {result['message']}")

        if not result["healthy"]:
            all_healthy = False

        # STOP condition: D-HALT-01
        if args.check_stop and name == "akshare" and result["consecutive_failures"] >= 3:
            from etf_quant_lab.risk.stop_conditions import STOPEngine, STOPCondition, STOPAction, STOPLayer
            engine = STOPEngine()
            engine.load_configs(Path("configs/stop_conditions"))
            engine.check("D-HALT-01", result["consecutive_failures"])
            triggered = engine.get_triggered()
            if triggered:
                print(f"\n  🛑 STOP triggered:")
                for t in triggered:
                    print(f"    {t.id}: {t.name} (value={t.current_value})")

    # Save report
    report_dir = Path("artifacts/reports")
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"provider_health_{date.today().isoformat()}.json"
    with open(report_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print(f"\n报告已保存: {report_path}")
    print(f"{'='*50}")

    if not all_healthy:
        print("⚠️  部分数据源不可用。")
        sys.exit(1)
    else:
        print("✅ 所有数据源正常。")

    sys.exit(0)


if __name__ == "__main__":
    main()
