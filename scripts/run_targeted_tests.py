from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
import os


ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _check(condition: bool, label: str) -> None:
    if not condition:
        raise AssertionError(label)
    print(f"PASS: {label}")


def main() -> int:
    from src.docx2md.pipeline.run_pipeline import run_pipeline
    from src.docx2md.preflight import reset_preflight_config
    from src.docx2md.preflight.config import describe_pdf_mode
    from src.docx2md.preflight.types import PDFPreflightConfig
    from src.docx2md.web.uploads import (
        is_supported_upload_suffix,
        resolve_upload_engine,
    )

    _check(
        describe_pdf_mode(PDFPreflightConfig(enabled=True)) == "deterministic",
        "deterministic PDF mode summary",
    )
    _check(
        describe_pdf_mode(PDFPreflightConfig(enabled=True, hybrid=True)) == "hybrid",
        "hybrid PDF mode summary",
    )
    _check(is_supported_upload_suffix("lesson.pdf"), "pdf upload accepted")
    _check(resolve_upload_engine("lesson.pdf") == "pdf", "pdf upload engine resolved")

    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        pdf = root / "sample.pdf"
        out = root / "output"
        pdf.write_bytes(b"%PDF-1.4\n")

        def fake_convert(pdf_path: Path, raw_dir: Path, config=None) -> dict[str, str]:
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / "sample.md").write_text(
                "# PDF Title\n\n![](figure-1.png)\n", encoding="utf-8"
            )
            (raw_dir / "figure-1.png").write_bytes(b"png")
            return {
                "markdown_path": str(raw_dir / "sample.md"),
            }

        os.environ["DOCX2MD_PDF_ENABLED"] = "true"
        reset_preflight_config()
        with (
            patch(
                "src.docx2md.pipeline.run_pipeline.convert_pdf_to_artifacts",
                side_effect=fake_convert,
            ),
            patch(
                "src.docx2md.pipeline.run_pipeline.require_pdf_preflight",
                return_value=object(),
            ),
        ):
            result = run_pipeline(pdf, out)
        reset_preflight_config()

        _check(result["engine"] == "pdf", "pipeline result includes pdf engine")
        _check(result["output_verified"] is True, "pipeline output verified")
        _check(Path(str(result["final_md"])).exists(), "pipeline final markdown exists")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: {exc}")
        raise SystemExit(1)
