# Mac Mini 一键启动指南

## 前提条件

### 1. 安装依赖

在 Mac Mini 上运行:

```bash
# 克隆项目
git clone <your-repo-url>
cd docx2md

# 安装依赖
pip install -e .

# 或使用 uv
uv pip install -e .
```

### 2. 安装并启动 LM Studio

```bash
# 方法 1: 从官网下载
# https://lmstudio.ai

# 方法 2: Homebrew
brew install lm-studio
```

## 一键启动

### 方式 1: 交互模式

```bash
./run_with_lmstudio.sh
```

脚本会自动:
1. 检查 LM Studio 是否运行
2. 如果未运行，提示你启动
3. 等待 LM Studio 就绪
4. 运行 docx2md 转换

### 方式 2: 直接转换

```bash
# 转换文件
./run_with_lmstudio.sh input.docx

# 指定输出目录
./run_with_lmstudio.sh input.docx ./my_output

# 检查 LM Studio 状态
./run_with_lmstudio.sh --check
```

### 方式 3: Python 直接调用

```python
from pathlib import Path
from docx2md.pipeline.run_pipeline import run_pipeline

# 确保 LM Studio 在运行
result = run_pipeline(
    doc_path=Path("input.docx"),
    output_dir=Path("./output"),
)

print(result)
```

## 配置选项

通过环境变量配置:

```bash
# LM Studio 地址
export LM_STUDIO_URL=http://localhost:1234/v1

# 模型名称
export MODEL_NAME=glm-4.6v-flash

# 启用 AI 质量检查
export DOCX2MD_LLM_ENABLED=true

# 自动修复设置
export DOCX2MD_LLM_AUTO_FIX_HIGH=true
export DOCX2MD_LLM_AUTO_FIX_MEDIUM=true
```

## 输出文件

转换完成后:

```
output/
├── s1/                      # S1 解析
├── s2/                      # S2 提取
├── s3/                      # S3 转换+还原
├── s4/                      # S4 质量门禁
├── s5/                      # S5 AI 质量检查
│   ├── quality_report.json  # 质量报告
│   └── fixed.md             # 修复后的 Markdown
└── final/                   # 最终输出
```

## 故障排除

### LM Studio 连接失败

```bash
# 检查 LM Studio 是否在运行
./run_with_lmstudio.sh --check

# 检查端口
curl http://localhost:1234/v1/models
```

### 模型未加载

1. 打开 LM Studio 应用
2. 搜索 `glm-4.6v-flash`
3. 下载模型
4. 点击 "Start Server"

## 性能建议

- Mac Mini 16GB: 建议使用 `glm-4.6v-flash` (9B, 8GB 内存)
- 如果内存不足，可以换更小的模型
