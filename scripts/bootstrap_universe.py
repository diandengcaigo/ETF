#!/usr/bin/env python3
"""
首次 Universe 初始化脚本：抓取 ETF 列表并建立元数据
用法: python scripts/bootstrap_universe.py --category EQUITY_ETF
"""

import argparse
import sys
from datetime import datetime, date
from pathlib import Path


def fetch_etf_list(category: str = "EQUITY_ETF") -> list:
    """从免费数据源获取 ETF 列表"""
    instruments = []
    try:
        import akshare as ak
        # 获取 ETF 基金列表
        df = ak.fund_etf_category_sina(symbol="ETF 基金")
        if df is not None and len(df) > 0:
            for _, row in df.iterrows():
                symbol = str(row.get("symbol", row.get("代码", "")))
                name = str(row.get("name", row.get("名称", "")))
                if symbol and name:
                    instruments.append({"symbol": symbol, "name": name, "source": "akshare"})
        print(f"[akshare] 获取到 {len(instruments)} 只 ETF")
    except ImportError:
        print("[akshare] 未安装，跳过")
    except Exception as e:
        print(f"[akshare] 获取失败: {e}")

    return instruments


def classify_etf(symbol: str, name: str) -> str:
    """根据代码/名称推断 ETF 类别"""
    name_upper = name.upper()

    # 债券 ETF
    if any(k in name for k in ["债", "国债", "公司债", "城投债", "转债"]):
        return "BOND_ETF"
    # 黄金 ETF
    if any(k in name for k in ["黄金", "黄金"]):
        return "GOLD_ETF"
    # 跨境 ETF
    if any(k in name for k in ["纳指", "标普", "恒生", "德国", "日经", "中概"]):
        return "CROSS_BORDER_ETF"
    # 货币 ETF
    if any(k in name for k in ["货币", "保证金", "理财"]):
        return "MONEY_MARKET_ETF"
    # 默认：股票 ETF
    return "EQUITY_ETF"


def main():
    parser = argparse.ArgumentParser(description="ETF Quant Lab Universe 初始化")
    parser.add_argument(
        "--category",
        default="ALL",
        choices=["ALL", "EQUITY_ETF", "BOND_ETF", "GOLD_ETF", "CROSS_BORDER_ETF", "MONEY_MARKET_ETF"],
        help="ETF 类别 (默认 ALL)",
    )
    args = parser.parse_args()

    print(f"ETF Quant Lab — Universe 初始化")
    print(f"时间: {datetime.now().isoformat()}")
    print(f"类别: {args.category}")
    print(f"{'='*50}")

    # 获取 ETF 列表
    etf_list = fetch_etf_list()

    if not etf_list:
        print("\n⚠️  未能获取 ETF 列表。请检查网络连接或稍后再试。")
        print("您可以手动准备数据文件: data/metadata/instruments/manual.csv")
        sys.exit(1)

    # 分类
    classified = {}
    for etf in etf_list:
        cat = classify_etf(etf["symbol"], etf["name"])
        if args.category != "ALL" and cat != args.category:
            continue
        if cat not in classified:
            classified[cat] = []
        classified[cat].append(etf)

    # 打印汇总
    print(f"\n{'='*50}")
    print("Universe 汇总:")
    total = 0
    for cat, etfs in sorted(classified.items()):
        print(f"  {cat:25s}: {len(etfs):4d} 只")
        total += len(etfs)

        # 打印前 5 只作为预览
        for etf in etfs[:5]:
            print(f"    {etf['symbol']:15s} {etf['name']}")
        if len(etfs) > 5:
            print(f"    ... 还有 {len(etfs) - 5} 只")

    print(f"\n{'='*50}")
    print(f"总计: {total} 只 ETF")
    print(f"\n下一步:")
    print(f"  1. 审核 Universe 列表: data/metadata/instruments/")
    print(f"  2. 下载日线数据: python -m etf_quant_lab.cli fetch --universe equity_etf_v1")
    print(f"  3. 运行回测:     python -m etf_quant_lab.cli run --strategy equal_weight")


if __name__ == "__main__":
    main()
