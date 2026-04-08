from pathlib import Path
import re
from unittest.mock import patch


def test_default_output_dir_uses_timestamp_suffix() -> None:
    from src.docx2md.web.paths import default_output_dir

    result = default_output_dir(Path("lesson.docx"), Path("output"))

    assert result.parent == Path("output")
    assert re.fullmatch(r"lesson_\d{8}_\d{6}(?:_\d+)?", result.name)


def test_engine_router_keeps_docx_and_pdf_distinct() -> None:
    from src.docx2md.pipeline.engine import resolve_engine
    from src.docx2md.preflight import reset_preflight_config

    assert resolve_engine(Path("lesson.docx")) == "docx"
    reset_preflight_config()
    with patch.dict("os.environ", {"DOCX2MD_PDF_ENABLED": "true"}, clear=False):
        reset_preflight_config()
        assert resolve_engine(Path("lesson.pdf")) == "pdf"
    reset_preflight_config()


def test_engine_router_rejects_pdf_when_disabled() -> None:
    from src.docx2md.pipeline.engine import resolve_engine
    from src.docx2md.preflight import reset_preflight_config

    with patch.dict("os.environ", {"DOCX2MD_PDF_ENABLED": "false"}, clear=False):
        reset_preflight_config()
        try:
            resolve_engine(Path("lesson.pdf"))
        except RuntimeError as exc:
            assert "DOCX2MD_PDF_ENABLED=true" in str(exc)
        else:
            raise AssertionError("PDF should be rejected when disabled")
    reset_preflight_config()
