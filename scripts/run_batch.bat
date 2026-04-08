@echo off
REM docx2md batch runner — uses .venv-marker (GPU-accelerated PDF)
REM
REM Usage:
REM   scripts\run_batch.bat <input_dir_or_files> <output_root> [--glob *.pdf]
REM   scripts\run_batch.bat a.pdf b.pdf --output-root output
REM   scripts\run_batch.bat .\pdfs .\output --glob "*.pdf"
REM
REM For PDF processing, set these env vars (or leave to defaults):
REM   set DOCX2MD_PDF_ENABLED=true
REM   set DOCX2MD_PDF_TORCH_DEVICE=cuda
REM   set DOCX2MD_PDF_TIMEOUT=600

setlocal

REM --- Configuration (edit these if needed) ---
set VENV_PYTHON=%~dp0..\.venv-marker\Scripts\python.exe
set VENV_PIP=%~dp0..\.venv-marker\Scripts\pip.exe

REM Default PDF settings
set DOCX2MD_PDF_ENABLED=true
set DOCX2MD_PDF_TORCH_DEVICE=cuda
set DOCX2MD_PDF_TIMEOUT=600
set PYTHONPATH=%~dp0..\src

REM --- Parse arguments ---
if "%~1"=="" (
    echo Usage: run_batch.bat INPUT [INPUT2...] --output-root DIR [--glob GLOB]
    exit /b 1
)

set COLLECT_MODE=files
set INPUTS=
set OUTPUT_ROOT=output
set GLOB_PATTERN=*.pdf

:parse_args
if "%~1"=="" goto run
if "%~1"=="--output-root" (
    set OUTPUT_ROOT=%~2
    shift
    shift
    goto parse_args
)
if "%~1"=="--glob" (
    set GLOB_PATTERN=%~2
    shift
    shift
    goto parse_args
)
if "%~1"=="--" (
    shift
    goto parse_args
)
REM If it looks like an option, complain; otherwise collect as input
echo.%~1 | findstr /i "\-" >nul
if %errorlevel%==0 (
    echo Unknown option: %~1
    exit /b 1
)
set INPUTS=%INPUTS% "%~1"
shift
goto parse_args

:run
if not defined INPUTS (
    echo No input files specified.
    exit /b 1
)

echo[ Batch runner: docx2md
echo[ VENV:        %VENV_PYTHON%
echo[ OUTPUT ROOT: %OUTPUT_ROOT%
echo[ PDF ENABLED: %DOCX2MD_PDF_ENABLED%
echo[ TORCH DEVICE: %DOCX2MD_PDF_TORCH_DEVICE%
echo[ PYTHONPATH:   %PYTHONPATH%
echo[
echo[ Inputs: %INPUTS%
echo[

REM Run the batch API via the marker venv
"%VENV_PYTHON%" -c "
import sys
sys.path.insert(0, r'%~dp0..\src')
from docx2md.pipeline.batch import main as batch_main
raise SystemExit(batch_main())
" -- %INPUTS% --output-root %OUTPUT_ROOT% --glob %GLOB_PATTERN%

set EXITCODE=%errorlevel%
if %EXITCODE% neq 0 (
    echo[
    echo[ Batch exited with code %EXITCODE%
)
exit /b %EXITCODE%
