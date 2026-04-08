"""Batch pipeline runner.

Processes multiple PDF/DOCX files sequentially through the S1-S5 pipeline.
"""

from __future__ import annotations

import sys
import logging
from pathlib import Path
from typing import Optional, Callable, Any

from .run_pipeline import run_pipeline, ProgressCallback

logger = logging.getLogger(__name__)


def _default_progress(stage: str, percent: int, message: str) -> None:
    print(f"[{stage}] {percent}% — {message}")


def batch_run_pipeline(
    input_paths: list[Path],
    output_root: Path,
    progress_cb: Optional[Callable[[str, int, str], None]] = None,
    continue_on_error: bool = True,
) -> dict[str, Any]:
    """Run the conversion pipeline on multiple files.

    Args:
        input_paths: List of input files (.docx or .pdf).
        output_root: Root directory under which per-file output folders are created.
        progress_cb: Optional callback(stage, percent, message) for progress reporting.
            If None, prints to stdout.
        continue_on_error: If True, continues processing remaining files when one fails.
            If False, raises on first error.

    Returns:
        dict with keys:
            - results: list of dicts, each {"path": str, "output_dir": Path, "error": str|None}
            - total: int — total files processed
            - succeeded: int — files converted successfully
            - failed: int — files that errored

    Each input file gets its own output folder named:
        <stem>_<timestamp>/

    Example:
        >>> from src.docx2md.pipeline.batch import batch_run_pipeline
        >>> from pathlib import Path
        >>> result = batch_run_pipeline(
        ...     [Path("a.pdf"), Path("b.pdf")],
        ...     Path("output/"),
        ... )
        >>> print(result["succeeded"], "/", result["total"])
    """
    cb = progress_cb or _default_progress
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    succeeded = 0
    failed = 0

    for i, doc_path in enumerate(input_paths, 1):
        stem = doc_path.stem
        timestamp = _timestamp()
        out_dir = output_root / f"{stem}_{timestamp}"

        cb("START", 0, f"[{i}/{len(input_paths)}] Starting: {doc_path.name}")

        try:
            result = run_pipeline(
                doc_path=doc_path,
                output_dir=out_dir,
                progress_cb=cb,
            )
            results.append(
                {
                    "path": str(doc_path),
                    "output_dir": str(out_dir),
                    "final_md": result.get("final_md"),
                    "engine": result.get("engine"),
                    "output_verified": result.get("output_verified"),
                    "error": None,
                }
            )
            succeeded += 1
            cb(
                "DONE",
                100,
                f"[{i}/{len(input_paths)}] Done: {doc_path.name} → {out_dir.name}/",
            )
        except Exception as exc:  # noqa: BLE001
            failed += 1
            error_msg = f"{type(exc).__name__}: {exc}"
            results.append(
                {
                    "path": str(doc_path),
                    "output_dir": str(out_dir),
                    "final_md": None,
                    "engine": None,
                    "output_verified": False,
                    "error": error_msg,
                }
            )
            cb(
                "FAIL",
                0,
                f"[{i}/{len(input_paths)}] FAILED: {doc_path.name} — {error_msg}",
            )
            if not continue_on_error:
                raise

    cb(
        "BATCH",
        100,
        f"Batch complete: {succeeded} succeeded, {failed} failed out of {len(input_paths)}",
    )

    return {
        "results": results,
        "total": len(input_paths),
        "succeeded": succeeded,
        "failed": failed,
    }


def _timestamp() -> str:
    from datetime import datetime

    return datetime.utcnow().strftime("%Y%m%d_%H%M%S")


# ---------------------------------------------------------------------------
# Script entry point
# ---------------------------------------------------------------------------

_USAGE = """\
docx2md batch converter

Usage:
  python -m docx2md.pipeline.batch <input_dir> <output_root> [--glob GLOB] [--sequential]
  python -m docx2md.pipeline.batch <file> [<file>...] --output-root <dir>

Examples:
  # Process all PDFs in a directory
  python -m docx2md.pipeline.batch ./pdfs ./output

  # Process specific files
  python -m docx2md.pipeline.batch a.pdf b.pdf --output-root ./output

  # With custom glob pattern
  python -m docx2md.pipeline.batch ./pdfs ./output --glob "*.pdf"
"""


def _collect_files(paths_or_dirs: list[str], glob_pattern: str) -> list[Path]:
    """Resolve CLI argument to a list of input paths."""
    input_paths: list[Path] = []
    for item in paths_or_dirs:
        p = Path(item)
        if p.is_dir():
            input_paths.extend(sorted(p.glob(glob_pattern)))
        elif p.is_file():
            input_paths.append(p)
        else:
            logger.warning("Skipping non-existent path: %s", item)
    return input_paths


def main(argv: Optional[list[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="docx2md-batch", description="Batch DOCX/PDF converter"
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        metavar="INPUT",
        help="Input file(s) or directory(ies). Directories are scanned with --glob.",
    )
    parser.add_argument(
        "--output-root",
        type=str,
        default="output",
        help="Root directory for per-file output folders (default: output/)",
    )
    parser.add_argument(
        "--glob",
        type=str,
        default="*.pdf",
        help="Glob pattern when INPUT is a directory (default: *.pdf)",
    )
    parser.add_argument(
        "--stop-on-error",
        action="store_true",
        help="Stop batch on first error instead of continuing",
    )
    parser.add_argument(
        "--engine",
        choices=["auto", "docx", "pdf"],
        default="auto",
        help="Force engine ('pdf' requires DOCX2MD_PDF_ENABLED=true)",
    )

    args = parser.parse_args(argv)

    # Configure engine override via env if requested
    if args.engine != "auto":
        import os

        os.environ["DOCX2MD_ENGINE_FORCED"] = args.engine

    input_paths = _collect_files(args.inputs, args.glob)
    if not input_paths:
        print("No input files found.", file=sys.stderr)
        return 1

    print(f"Batch: {len(input_paths)} file(s) → {args.output_root}/")

    result = batch_run_pipeline(
        input_paths=input_paths,
        output_root=Path(args.output_root),
        progress_cb=None,
        continue_on_error=not args.stop_on_error,
    )

    print()
    print(
        f"Results: {result['succeeded']}/{result['total']} succeeded, {result['failed']} failed"
    )
    for r in result["results"]:
        status = "OK" if r["error"] is None else f"FAIL: {r['error']}"
        print(f"  [{status}] {r['path']}")

    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
