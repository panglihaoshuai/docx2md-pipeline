"""Marker PDF conversion wrapper.

Wraps the marker_single CLI for PDF to Markdown conversion.
"""

from pathlib import Path
import os
import subprocess
import tempfile

from ..preflight import get_pdf_preflight_config
from ..preflight.availability import get_marker_command_base
from ..preflight.types import PDFPreflightConfig


class MarkerExecutionError(RuntimeError):
    """Raised when Marker CLI execution fails."""

    pass


def _resolve_torch_device(requested_device: str | None) -> str | None:
    if not requested_device:
        return None

    if requested_device != "cuda":
        return requested_device

    try:
        import torch

        if torch.cuda.is_available():
            return requested_device
    except ImportError:
        pass

    return "cpu"


def convert_pdf_to_artifacts(
    pdf_path: Path,
    output_dir: Path,
    config: PDFPreflightConfig | None = None,
) -> dict[str, str]:
    """Convert a PDF file to markdown and extracted images using Marker.

    Args:
        pdf_path: Path to the input PDF file.
        output_dir: Directory where Marker outputs will be written.
        config: PDFPreflightConfig with Marker settings.
            Uses defaults from environment if not provided.

    Returns:
        dict with keys:
            - markdown_path: str — path to generated .md file
            - images_dir: str — path to images/ subdirectory

    Raises:
        MarkerExecutionError: If PDF not found, Marker fails, or output missing.
    """
    if not pdf_path.exists():
        raise MarkerExecutionError(f"PDF not found: {pdf_path}")

    config = config or get_pdf_preflight_config()

    output_dir.mkdir(parents=True, exist_ok=True)

    command_base = get_marker_command_base()
    if not command_base:
        raise MarkerExecutionError(
            "Marker is not installed or not importable in this Python environment."
        )

    # Build Marker command
    command = [
        *command_base,
        str(pdf_path.resolve()),
        "--output_dir",
        str(output_dir.resolve()),
        "--pdftext_workers",
        str(config.workers),
        "--disable_multiprocessing",
        "--disable_tqdm",
    ]

    if config.force_ocr or config.ocr:
        command.append("--force_ocr")
    else:
        command.append("--disable_ocr")

    # Prepare environment
    env = None
    resolved_device = _resolve_torch_device(config.torch_device)
    if resolved_device:
        env = os.environ.copy()
        env["TORCH_DEVICE"] = resolved_device

    try:
        with tempfile.TemporaryDirectory(prefix="marker-run-") as temp_dir:
            stdout_path = Path(temp_dir) / "stdout.log"
            stderr_path = Path(temp_dir) / "stderr.log"
            with (
                stdout_path.open(
                    "w", encoding="utf-8", errors="replace"
                ) as stdout_file,
                stderr_path.open(
                    "w", encoding="utf-8", errors="replace"
                ) as stderr_file,
            ):
                result = subprocess.run(
                    command,
                    stdout=stdout_file,
                    stderr=stderr_file,
                    text=True,
                    timeout=config.timeout,
                    check=False,
                    env=env,
                )

            stdout_text = stdout_path.read_text(encoding="utf-8", errors="replace")
            stderr_text = stderr_path.read_text(encoding="utf-8", errors="replace")
    except (subprocess.SubprocessError, OSError) as exc:
        raise MarkerExecutionError(f"Marker execution failed: {exc}") from exc

    if result.returncode != 0:
        details = stderr_text.strip() or stdout_text.strip() or "unknown error"
        raise MarkerExecutionError(
            f"Marker exited with code {result.returncode}: {details}"
        )

    # Validate outputs
    stem = pdf_path.stem
    artifact_dir = output_dir / stem
    if artifact_dir.exists() and artifact_dir.is_dir():
        base_dir = artifact_dir
    else:
        base_dir = output_dir

    markdown_path = base_dir / f"{stem}.md"
    images_dir = base_dir / "images"

    if not markdown_path.exists():
        raise MarkerExecutionError(
            f"Marker did not produce expected output: {markdown_path}"
        )

    if markdown_path.stat().st_size == 0:
        raise MarkerExecutionError(f"Marker produced empty output: {markdown_path}")

    return {
        "markdown_path": str(markdown_path),
        "images_dir": str(images_dir),
        "artifact_dir": str(base_dir),
    }
