from pathlib import Path


def test_pdf_mode_summary_from_config() -> None:
    from src.docx2md.preflight.types import PDFPreflightConfig
    from src.docx2md.preflight.config import describe_pdf_mode

    assert describe_pdf_mode(PDFPreflightConfig(enabled=True)) == "deterministic"
    assert describe_pdf_mode(PDFPreflightConfig(enabled=True, hybrid=True)) == "hybrid"
    assert describe_pdf_mode(PDFPreflightConfig(enabled=True, ocr=True)) == "ocr"
