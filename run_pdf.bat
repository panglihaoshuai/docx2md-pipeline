@echo off
REM docx2md single-file PDF runner — uses .venv-marker (GPU-accelerated)
REM
REM Usage:
REM   run_pdf.bat input.pdf
REM   run_pdf.bat input.pdf output\

setlocal

set VENV_PYTHON=%~dp0.venv-marker\Scripts\python.exe
set PYTHONPATH=%~dp0src

REM Default PDF settings
set DOCX2MD_PDF_ENABLED=true
set DOCX2MD_PDF_TORCH_DEVICE=cuda
set DOCX2MD_PDF_TIMEOUT=600

if "%~1"=="" (
    echo Usage: run_pdf.bat INPUT.pdf [OUTPUT_DIR]
    exit /b 1
)

set INPUT=%~f1
set OUTPUT_ROOT=%~2
if "%OUTPUT_ROOT%"=="" set OUTPUT_ROOT=output

"%VENV_PYTHON%" -c "
import sys, os
sys.path.insert(0, r'%~dp0src')
os.environ['DOCX2MD_PDF_ENABLED'] = 'true'
os.environ['DOCX2MD_PDF_TORCH_DEVICE'] = 'cuda'
os.environ['DOCX2MD_PDF_TIMEOUT'] = '600'
from pathlib import Path
from src.docx2md.pipeline.run_pipeline import run_pipeline
result = run_pipeline(Path(r'%INPUT%'), Path(r'%OUTPUT_ROOT%'))
print('engine:', result['engine'])
print('verified:', result['output_verified'])
print('output:', result['final_md'])
"

exit /b %errorlevel%
