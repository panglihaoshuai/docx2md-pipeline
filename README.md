# Docx2md

> 将 DOCX 文档转换为高质量 Markdown 的本地工具

![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)
![License](https://img.shields.io/badge/License-MIT-green.svg)

## 特性

- **多阶段处理流水线** (S1 → S2 → S3 → S4)，每阶段有质量门禁
- **图片和表格处理**：自动提取、验证、还原
- **占位符系统**：`[[IMAGE:N]]`、`[[TABLE:N]]`
- **质量评分**：自动评估转换质量
- **Web UI**：本地可视化界面
- **Agent 友好**：支持 MCP 集成

## 安装

```bash
# 克隆仓库
git clone <repo-url>
cd docx2md

# 安装依赖
pip install -e .

# 或使用 uv
uv pip install -e .
```

## 快速开始

### Web UI 方式

```bash
# 启动本地 Web 服务
python -m docx2md.web

# 访问 http://127.0.0.1:7860
```

### 命令行方式

```bash
python -m docx2md.web --port 8080
```

### Python API

```python
from pathlib import Path
from docx2md.pipeline.run_pipeline import run_pipeline

# 运行转换流水线
result = run_pipeline(
    doc_path=Path("input.docx"),
    output_dir=Path("./output"),
)

print(result)  # {'converted': '...', 'restored': '...', ...}
```

## 工作流程

```
┌─────────────────────────────────────────────────────────────────┐
│                        S1: 解析阶段                               │
│  ┌─────────┐    ┌─────────────┐    ┌───────────────────────┐  │
│  │ 解析docx │ -> │ 提取图片/表格 │ -> │ 验证并打包 Bundle    │  │
│  └─────────┘    └─────────────┘    └───────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        S2: 提取阶段                             │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────┐   │
│  │ 分配 Blocks │ -> │ 生成 Stub    │ -> │ 构建 Manifest   │   │
│  └─────────────┘    └─────────────┘    └─────────────────┘   │
│                                                                  │
│  输出: blocks.json + block_allocations.json + converter_source.docx
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                     S3: 转换 + 还原阶段                          │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────┐   │
│  │ MarkItDown  │ -> │ 扫描占位符   │ -> │ 还原图片/表格    │   │
│  │  转 Markdown │    │             │    │ 到目标位置       │   │
│  └─────────────┘    └─────────────┘    └─────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                        S4: 质量门禁                              │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────┐   │
│  │ 硬性检查    │ -> │ 质量评分    │ -> │ 打包最终输出     │   │
│  └─────────────┘    └─────────────┘    └─────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## 输出结构

```
output/
├── s1/                      # S1 阶段输出
│   └── s1_debug_snapshot.json
├── s2/                      # S2 阶段输出
│   ├── blocks.json
│   ├── block_allocations.json
│   ├── converter_source.docx
│   ├── manifest.json
│   └── assets/
│       ├── images/
│       └── tables/
├── s3/                      # S3 阶段输出
│   ├── converted.md         # 初次转换结果
│   ├── restored.md          # 还原后的最终结果
│   └── placeholder_*.json
├── s4/                      # S4 阶段输出
│   └── final_pack/
└── final/                   # 最终输出
    └── output.md
```

## 占位符格式

| 类型 | 占位符 | 示例 |
|------|--------|------|
| 图片 | `[[IMAGE:N]]` | `[[IMAGE:1]]`, `[[IMAGE:2]]` |
| 表格 | `[[TABLE:N]]` | `[[TABLE:1]]` |

## 配置

### 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `DOCX2MD_PORT` | Web 服务端口 | `7860` |

### 依赖

- Python 3.10+
- python-docx >= 1.1.0
- markitdown >= 0.0.1
- fastapi >= 0.109.0
- uvicorn >= 0.27.0

## 开发

```bash
# 安装开发依赖
pip install -e ".[dev]"

# 运行测试
pytest

# 代码检查
ruff check src/
```

## 许可证

MIT License
