from pathlib import Path
from typing import cast
from unittest.mock import patch


def test_pdf_pipeline_result_exposes_engine_mode_and_output_paths(
    tmp_path: Path,
) -> None:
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

    assert result["engine"] == "pdf"
    assert result["pdf_mode"] in {"deterministic", "hybrid", "ocr"}
    assert cast(str, result["output_dir"]).endswith("output")
    assert cast(str, result["pictures_dir"]).endswith("picturs")
    assert Path(cast(str, result["final_md"])).exists()
