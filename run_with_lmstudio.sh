#!/bin/bash
#
# Docx2md + LM Studio 一键启动脚本
# 
# 使用方法:
#   ./run_with_lmstudio.sh                    # 交互模式
#   ./run_with_lmstudio.sh --check           # 检查 LM Studio 状态
#   ./run_with_lmstudio.sh input.docx        # 处理指定文件
#

set -e

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 配置
LM_STUDIO_URL="${LM_STUDIO_URL:-http://localhost:1234/v1}"
MODEL_NAME="${MODEL_NAME:-glm-4.6v-flash}"
CHECK_INTERVAL=2
MAX_WAIT_TIME=120

# 打印带颜色的消息
print_status() {
    echo -e "${BLUE}[状态]${NC} $1"
}

print_success() {
    echo -e "${GREEN}[成功]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[警告]${NC} $1"
}

print_error() {
    echo -e "${RED}[错误]${NC} $1"
}

# 检查 LM Studio 是否运行
check_lm_studio() {
    print_status "检查 LM Studio (${LM_STUDIO_URL})..."
    
    if curl -s --max-time 5 "${LM_STUDIO_URL}/models" > /dev/null 2>&1; then
        print_success "LM Studio 运行中!"
        
        # 获取可用模型
        models=$(curl -s "${LM_STUDIO_URL}/models" | grep -o '"id":"[^"]*"' | head -5 || echo "无法获取模型列表")
        echo "  可用模型: $models"
        return 0
    else
        print_error "LM Studio 未运行"
        return 1
    fi
}

# 等待 LM Studio 启动
wait_for_lm_studio() {
    print_status "等待 LM Studio 启动..."
    
    elapsed=0
    while [ $elapsed -lt $MAX_WAIT_TIME ]; do
        if curl -s --max-time 5 "${LM_STUDIO_URL}/models" > /dev/null 2>&1; then
            print_success "LM Studio 已就绪! (等待了 ${elapsed}秒)"
            return 0
        fi
        
        sleep $CHECK_INTERVAL
        elapsed=$((elapsed + CHECK_INTERVAL))
        
        # 每 10 秒打印一次等待消息
        if [ $((elapsed % 10)) -eq 0 ]; then
            echo -n "."
        fi
    done
    
    print_error "等待超时 (${MAX_WAIT_TIME}秒)"
    return 1
}

# 启动 LM Studio (如果未运行)
start_lm_studio() {
    if check_lm_studio; then
        return 0
    fi
    
    print_warning "LM Studio 未运行"
    echo ""
    echo "请手动启动 LM Studio:"
    echo "  1. 打开 LM Studio 应用"
    echo "  2. 搜索并下载模型: ${MODEL_NAME}"
    echo "  3. 点击 'Start Server'"
    echo ""
    echo "或者在终端运行: open -a 'LM Studio'"
    echo ""
    
    # 询问是否等待
    read -p "是否等待 LM Studio 启动? (y/n): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        wait_for_lm_studio
    else
        return 1
    fi
}

# 运行 docx2md
run_docx2md() {
    local input_file="$1"
    local output_dir="${2:-./outputs}"
    
    if [ -z "$input_file" ]; then
        print_error "请指定输入文件"
        echo "用法: $0 <input.docx> [output_dir]"
        return 1
    fi
    
    if [ ! -f "$input_file" ]; then
        print_error "文件不存在: $input_file"
        return 1
    fi
    
    print_status "开始转换: $input_file"
    
    # 设置环境变量
    export DOCX2MD_LLM_ENABLED=true
    export DOCX2MD_LLM_BASE_URL="${LM_STUDIO_URL}"
    export DOCX2MD_LLM_MODEL="${MODEL_NAME}"
    export DOCX2MD_LLM_AUTO_FIX_HIGH=true
    export DOCX2MD_LLM_AUTO_FIX_MEDIUM=true
    
    # 运行 Python
    python3 -c "
from pathlib import Path
from docx2md.pipeline.run_pipeline import run_pipeline

result = run_pipeline(
    doc_path=Path('$input_file'),
    output_dir=Path('$output_dir'),
)
print('转换完成!')
print(f'输出目录: $output_dir')
print(f'质量报告: $output_dir/s5/quality_report.json')
"
    
    print_success "转换完成!"
}

# 主程序
main() {
    echo "=========================================="
    echo "  Docx2md + LM Studio 一键启动"
    echo "=========================================="
    echo ""
    
    case "${1:-}" in
        --check|-c)
            check_lm_studio
            ;;
        --help|-h)
            echo "用法: $0 [选项] [输入文件] [输出目录]"
            echo ""
            echo "选项:"
            echo "  --check, -c     检查 LM Studio 状态"
            echo "  --help, -h      显示帮助"
            echo ""
            echo "示例:"
            echo "  $0 --check                    # 检查 LM Studio"
            echo "  $0 input.docx                 # 转换文件"
            echo "  $0 input.docx ./output        # 指定输出目录"
            echo ""
            echo "环境变量:"
            echo "  LM_STUDIO_URL    LM Studio 地址 (默认: http://localhost:1234/v1)"
            echo "  MODEL_NAME       模型名称 (默认: glm-4.6v-flash)"
            ;;
        *)
            # 先检查 LM Studio
            if ! check_lm_studio; then
                echo ""
                read -p "是否启动 LM Studio? (y/n): " -n 1 -r
                echo
                if [[ $REPLY =~ ^[Yy]$ ]]; then
                    # 尝试打开 LM Studio
                    if command -v open &> /dev/null; then
                        open -a "LM Studio" 2>/dev/null || print_warning "无法自动启动 LM Studio，请手动打开"
                    fi
                    wait_for_lm_studio || exit 1
                else
                    print_warning "将在没有 AI 质量检查的情况下继续..."
                fi
            fi
            
            # 如果有参数，运行转换
            if [ -n "${1:-}" ]; then
                run_docx2md "$@"
            else
                echo ""
                echo "请指定要转换的文件:"
                echo "  $0 <input.docx> [output_dir]"
                echo ""
                echo "或使用 --check 检查 LM Studio 状态"
            fi
            ;;
    esac
}

main "$@"
