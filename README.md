# docx2md

本地双引擎文档转 Markdown 工具：

- **DOCX 引擎**：保留现有 DOCX 流水线
- **PDF 引擎**：使用 Marker (GPU 加速) 作为识别入口
- **共享下游**：还原、质量门禁、输出验证、Web 界面、公用输出结构

## 当前能力

- 支持 `.docx` 和 `.pdf` 上传/处理
- 最终输出强制写入 `output/<name>_<timestamp>/`
- 最终 Markdown 文件名强制为 `<name>_<timestamp>.md`
- 输出后强制校验文件存在且非空
- PDF 路径支持可选 `OCR` / `hybrid` 配置，默认关闭
- LM Studio 不可用时，S5 会明确跳过，不会伪装成功

## 架构

```text
              +--------------------+
              |  input: docx/pdf   |
              +---------+----------+
                        |
                        v
              +--------------------+
              |   engine router    |
              +-----+---------+----+
                    |         |
                 DOCX|         |PDF
                    |         |
                     v         v
      +------------------+   +-----------------------+
      | existing DOCX    |   | Marker PDF            |
      | parser/material  |   | wrapper + adapter     |
      +---------+--------+   +-----------+-----------+
                \_______________________/
                        |
                        v
      +---------------------------------------------+
      | shared downstream: restore -> gates -> pack |
      +---------------------------------------------+
                        |
                        v
      +---------------------------------------------+
      | output/<name>_<timestamp>/<same-name>.md    |
      +---------------------------------------------+
```

## 安装

```bash
pip install -e .

# 开发依赖
pip install -e ".[dev]"
```

## 额外依赖

### DOCX 路径

- Python 3.10+
- `python-docx`
- `markitdown`

### PDF 路径

- Python 3.10+
- Marker PDF：`pip install marker-pdf`
- PyTorch（用于 GPU 加速）

默认约定：

- Marker 命令：`marker`（或 `marker_single`）
- GPU 设备：`cuda`（自动检测，需 NVIDIA GPU + CUDA）

可以通过环境变量覆盖。

## 快速开始

### Web UI

```bash
python -m docx2md.web
```

默认访问：`http://127.0.0.1:7860`

### Python API

```python
from pathlib import Path
from docx2md.pipeline.run_pipeline import run_pipeline

result = run_pipeline(
    doc_path=Path("input.docx"),
    output_dir=Path("output/demo_20260323_120000"),
)

print(result["engine"])
print(result["final_md"])
print(result["output_verified"])
```

PDF 也使用同一个入口：

```python
result = run_pipeline(
    doc_path=Path("input.pdf"),
    output_dir=Path("output/demo_pdf_20260323_120000"),
)
```

## 输出结构

```text
output/
└── <name>_<timestamp>/
    ├── <name>_<timestamp>.md
    ├── picturs/
    │   └── *.png|jpg|...
    ├── _meta/
    │   ├── audit.json
    │   ├── llm_bundle.json
    │   ├── llm_prompt.txt
    │   ├── s1/
    │   ├── s2/
    │   ├── s3/
    │   ├── s4/
    │   └── final/
    └── s5/
        ├── quality_report.json   # 若启用且可用
        └── fixed.md              # 若产生修复结果
```

## PDF 配置

环境变量前缀：`DOCX2MD_PDF_`

| 变量 | 默认值 | 说明 |
|---|---|---|
| `ENABLED` | `false` | 是否启用 PDF 处理路径 |
| `HYBRID` | `false` | 是否开启 hybrid 模式 |
| `OCR` | `false` | 是否强制 OCR |
| `TIMEOUT` | `300` | 执行超时秒数 |
| `TORCH_DEVICE` | `cuda` | PyTorch 设备，`cuda` 或 `cpu` |
| `WORKERS` | `1` | Marker worker 数量（GPU 内存约束下建议 1） |
| `OCR_LANGUAGE` | `eng` | OCR 语言，如 `chi_sim+eng` |
| `OCR_DPI` | `300` | OCR DPI |

示例：

```bash
set DOCX2MD_PDF_ENABLED=true
set DOCX2MD_PDF_HYBRID=true
set DOCX2MD_PDF_OCR=true
set DOCX2MD_PDF_OCR_LANGUAGE=chi_sim+eng
python -m docx2md.web
```

默认模式是 **deterministic**，即：

- 不开 `OCR`
- 不开 `hybrid`
- 只使用本地基础 PDF 路径

## 测试与烟测

### 稳定定向测试

当前环境里直接跑 `pytest` 可能出现进程退出卡住，所以提供了稳定入口：

```bash
python scripts/run_targeted_tests.py
```

### 双引擎烟测

```bash
python scripts/run_smoke_checks.py
```

这个脚本会验证：

- DOCX 成功路径
- PDF 成功路径（使用受控 mock 包装器）
- PDF 失败路径（受控报错，不静默成功）

## 故障排查 / Troubleshooting

### 1. Web 页面显示成功，但 `output/` 里没有文件

先看结果里的：

- `output_dir`
- `final_md`
- `output_verified`

现在流水线会强制校验：

- 最终文件必须存在
- 文件大小必须大于 0

如果失败，会抛出明确错误，而不是口头说成功。

### 2. PDF 无法运行，提示 Marker 不可用

确认 Marker 已安装：

```bash
marker --version
```

如未安装：

```bash
pip install marker-pdf
```

如 GPU 不可用，Marker 会自动回退到 CPU（处理速度较慢）。确保 `DOCX2MD_PDF_TORCH_DEVICE=cuda`（如需 GPU 加速）。

### 3. PDF 需要 OCR 或扫描件支持

默认不会开启 OCR。对于扫描 PDF，需要显式开启：

- `DOCX2MD_PDF_OCR=true`
- 或 `DOCX2MD_PDF_HYBRID=true`

### 4. LM Studio 不可用

这不会阻止主流程完成，但 S5 会跳过，并在日志中明确提示：

```text
LM Studio not available, skipping S5 quality gate
```

### 5. 如何知道当前用的是哪个引擎

结果 payload 和 Web job/result 中都会包含：

- `engine`: `docx` / `pdf`
- `pdf_mode`: `deterministic` / `hybrid` / `ocr`（仅 PDF 路径）

## 开发说明

推荐先跑：

```bash
python scripts/run_targeted_tests.py
python scripts/run_smoke_checks.py
```

如果本机 `pytest` 行为稳定，再补跑：

```bash
python -m pytest
```
