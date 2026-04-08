from pathlib import Path
from typing import cast
from unittest.mock import patch


def test_run_pipeline_pdf_can_finish_with_mocked_wrapper(tmp_path: Path) -> None:
    from src.docx2md.pipeline.run_pipeline import run_pipeline
    from src.docx2md.preflight import reset_preflight_config

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")

    def fake_convert(pdf_path: Path, raw_dir: Path, config=None) -> dict[str, str]:
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "sample.md").write_text(
            "# PDF Title\n\n![](figure-1.png)\n", encoding="utf-8"
        )
        (raw_dir / "sample.json").write_text("{}", encoding="utf-8")
        (raw_dir / "figure-1.png").write_bytes(b"png")
        return {
            "markdown_path": str(raw_dir / "sample.md"),
            "json_path": str(raw_dir / "sample.json"),
        }

    with patch.dict("os.environ", {"DOCX2MD_PDF_ENABLED": "true"}, clear=False):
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
            result = run_pipeline(pdf_path, tmp_path / "output")
    reset_preflight_config()

    assert result["output_verified"] is True
    assert Path(cast(str, result["final_md"])).exists()


def test_web_upload_accepts_pdf_and_records_engine() -> None:
    from src.docx2md.web.uploads import (
        is_supported_upload_suffix,
        resolve_upload_engine,
    )

    assert is_supported_upload_suffix("lesson.docx") is True
    assert is_supported_upload_suffix("lesson.pdf") is True
    assert is_supported_upload_suffix("lesson.txt") is False
    assert resolve_upload_engine("lesson.docx") == "docx"
    assert resolve_upload_engine("lesson.pdf") == "pdf"
