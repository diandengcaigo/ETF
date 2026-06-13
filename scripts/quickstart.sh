#!/usr/bin/env bash
# ==========================================
# ETF Quant Lab — 快速启动脚本
# 用法: bash scripts/quickstart.sh
# 系统要求: Python 3.11+, Linux/macOS/WSL
# ==========================================

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo "=========================================="
echo " ETF Quant Lab — 快速启动"
echo " A 股 ETF 周频轮动量化研究平台"
echo "=========================================="
echo ""

# 1. 检查 Python 版本
echo -e "${YELLOW}[1/6]${NC} 检查 Python 版本..."
if command -v python3.11 &> /dev/null; then
    PYTHON=python3.11
elif command -v python3 &> /dev/null; then
    PYTHON=python3
    version=$($PYTHON -c "import sys; print(sys.version_info[1])")
    if [ "$version" -lt 11 ]; then
        echo -e "${RED}错误: 需要 Python 3.11+，当前版本 3.$version${NC}"
        echo "请安装 Python 3.11 或更高版本"
        exit 1
    fi
else
    echo -e "${RED}错误: 未找到 Python 3${NC}"
    exit 1
fi
echo -e "  ${GREEN}✓${NC} $($PYTHON --version)"

# 2. 创建虚拟环境
echo -e "${YELLOW}[2/6]${NC} 创建虚拟环境..."
if [ ! -d ".venv" ]; then
    $PYTHON -m venv .venv
fi
source .venv/bin/activate
echo -e "  ${GREEN}✓${NC} 虚拟环境就绪"

# 3. 安装依赖
echo -e "${YELLOW}[3/6]${NC} 安装依赖..."
pip install --upgrade pip -q
pip install -e ".[dev]" -q
echo -e "  ${GREEN}✓${NC} 依赖安装完成"

# 4. 初始化数据目录
echo -e "${YELLOW}[4/6]${NC} 初始化数据目录..."
$PYTHON scripts/bootstrap_universe.py --category EQUITY_ETF 2>/dev/null || {
    echo -e "  ${YELLOW}⚠${NC}  Universe 初始化失败（可能需要网络连接）"
    echo "  您可以稍后手动运行: python scripts/bootstrap_universe.py"
}

# 5. 运行第一个回测
echo -e "${YELLOW}[5/6]${NC} 运行首个回测（等权基准）..."
$PYTHON -m etf_quant_lab.cli run \
    --strategy equal_weight \
    --start 2024-01-01 \
    --end 2024-12-31 2>/dev/null || {
    echo -e "  ${YELLOW}⚠${NC}  回测运行失败（可能数据尚未就绪）"
    echo "  这是正常的——请先确保数据已下载"
}

# 6. 生成报告
echo -e "${YELLOW}[6/6]${NC} 生成 HTML 报告..."
$PYTHON -m etf_quant_lab.cli report \
    --run-id latest \
    --output artifacts/reports/quickstart_report.html 2>/dev/null || {
    echo -e "  ${YELLOW}⚠${NC}  报告生成跳过（回测未运行）"
}

echo ""
echo "=========================================="
echo -e " ${GREEN}快速启动完成！${NC}"
echo ""
echo " 项目目录: $(pwd)"
echo " 文档:     docs/"
echo " 配置:     configs/"
echo " 数据:     data/ （需自行下载）"
echo " 测试:     pytest tests/"
echo ""
echo " 下一步:"
echo "   1. 配置数据源: 编辑 configs/providers/"
echo "   2. 下载数据:   python scripts/bootstrap_universe.py"
echo "   3. 运行回测:   python -m etf_quant_lab.cli run --help"
echo "   4. 阅读文档:   docs/v6.3.4_补充建议_基于PM审阅.md"
echo "=========================================="
