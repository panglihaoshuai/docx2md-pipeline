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
    from docx import Document

    from src.docx2md.conversion.marker_wrapper import (
        MarkerExecutionError,
    )
    from src.docx2md.pipeline.run_pipeline import run_pipeline
    from src.docx2md.preflight import reset_preflight_config

    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)

        # DOCX success smoke
        docx_path = root / "sample.docx"
        doc = Document()
        doc.add_heading("Smoke DOCX", level=1)
        doc.add_paragraph("This is a DOCX smoke test.")
        doc.save(docx_path)
        docx_out = root / "docx_output"
        docx_result = run_pipeline(docx_path, docx_out)
        _check(docx_result["engine"] == "docx", "docx pipeline reports docx engine")
        _check(docx_result["output_verified"] is True, "docx output verified")
        _check(
            Path(str(docx_result["final_md"])).exists(), "docx final markdown exists"
        )

        # PDF success smoke with mocked wrapper
        pdf_path = root / "sample.pdf"
        pdf_path.write_bytes(b"%PDF-1.4\n")
        pdf_out = root / "pdf_output"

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
            pdf_result = run_pipeline(pdf_path, pdf_out)

        _check(pdf_result["engine"] == "pdf", "pdf pipeline reports pdf engine")
        _check(pdf_result["output_verified"] is True, "pdf output verified")
        _check(Path(str(pdf_result["final_md"])).exists(), "pdf final markdown exists")
        _check(
            (pdf_out / "picturs" / "figure-1.png").exists(),
            "pdf image asset copied to picturs",
        )

        # PDF failure smoke with controlled error
        invalid_pdf = root / "invalid.pdf"
        invalid_pdf.write_bytes(b"not a real pdf")

        with (
            patch(
                "src.docx2md.pipeline.run_pipeline.convert_pdf_to_artifacts",
                side_effect=MarkerExecutionError("invalid pdf fixture"),
            ),
            patch(
                "src.docx2md.pipeline.run_pipeline.require_pdf_preflight",
                return_value=object(),
            ),
        ):
            try:
                run_pipeline(invalid_pdf, root / "invalid_output")
            except RuntimeError as exc:
                _check(
                    "PDF conversion failed: invalid pdf fixture" in str(exc),
                    "pdf failure path is controlled",
                )
            else:
                raise AssertionError("invalid pdf should fail")
        reset_preflight_config()

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: {exc}")
        raise SystemExit(1)
