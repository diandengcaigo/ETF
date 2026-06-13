#!/usr/bin/env python3
"""
每日数据源可用性检测
建议通过 cron 每日运行：
  0 9 * * 1-5 cd /path/to/project && python scripts/provider_health.py
"""

import sys
import time
import json
from datetime import datetime, date
from pathlib import Path

PROVIDERS = ["akshare", "tushare"]
TEST_SYMBOL = "SH.510300"  # 沪深 300ETF，流动性最好
TEST_START = "2025-01-01"
TEST_END = "2025-01-10"


def check_provider(name: str) -> dict:
    """检测单个数据源是否可用"""
    result = {
        "provider": name,
        "timestamp": datetime.now().isoformat(),
        "healthy": False,
        "message": "",
        "test_symbol": TEST_SYMBOL,
        "bars_count": 0,
    }

    try:
        # 动态加载 Provider，避免 import 失败阻塞整个脚本
        if name == "akshare":
            try:
                import akshare as ak
                # 测试获取 ETF 历史数据
                df = ak.fund_etf_hist_em(
                    symbol="510300",
                    period="daily",
                    start_date=TEST_START.replace("-", ""),
                    end_date=TEST_END.replace("-", ""),
                )
                result["bars_count"] = len(df)
                result["healthy"] = len(df) > 0
                result["message"] = f"成功获取 {len(df)} 条数据" if result["healthy"] else "返回空数据"
            except ImportError:
                result["message"] = "akshare 未安装"
            except Exception as e:
                result["message"] = str(e)[:200]

        elif name == "tushare":
            try:
                import tushare as ts
                pro = ts.pro_api()
                df = pro.fund_daily(ts_code="510300.SH", start_date=TEST_START, end_date=TEST_END)
                result["bars_count"] = len(df) if df is not None else 0
                result["healthy"] = result["bars_count"] > 0
                result["message"] = f"成功获取 {result['bars_count']} 条数据" if result["healthy"] else "返回空数据或权限不足"
            except ImportError:
                result["message"] = "tushare 未安装"
            except Exception as e:
                result["message"] = str(e)[:200]

        else:
            result["message"] = f"未知 Provider: {name}"

    except Exception as e:
        result["message"] = f"异常: {str(e)[:200]}"

    return result


def main():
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

    # 保存结果
    report_dir = Path("artifacts/reports")
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"provider_health_{date.today().isoformat()}.json"
    with open(report_path, "w") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\n报告已保存: {report_path}")

    print(f"\n{'='*50}")
    if not all_healthy:
        print("⚠️  部分数据源不可用。请检查网络连接和数据源状态。")
        sys.exit(1)
    else:
        print("✅ 所有数据源正常。")

    sys.exit(0)


if __name__ == "__main__":
    main()
