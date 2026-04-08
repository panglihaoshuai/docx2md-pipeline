import json
from pathlib import Path


def test_adapt_pdf_outputs_writes_minimal_shared_artifacts(tmp_path: Path) -> None:
    from src.docx2md.conversion.pdf_adapter import adapt_pdf_outputs

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    markdown_path = raw_dir / "sample.md"
    markdown_path.write_text("# Title\n\n![](figure-1.png)\n", encoding="utf-8")
    json_path = raw_dir / "sample.json"
    json_path.write_text("{}", encoding="utf-8")
    (raw_dir / "figure-1.png").write_bytes(b"png")

    result = adapt_pdf_outputs(
        pdf_path=pdf_path,
        markdown_path=markdown_path,
        json_path=json_path,
        raw_output_dir=raw_dir,
        s2_dir=tmp_path / "s2",
        s3_dir=tmp_path / "s3",
    )

    blocks = json.loads((tmp_path / "s2" / "blocks.json").read_text(encoding="utf-8"))
    manifest = json.loads(
        (tmp_path / "s2" / "manifest.json").read_text(encoding="utf-8")
    )
    converted = (tmp_path / "s3" / "converted.md").read_text(encoding="utf-8")

    assert result["converted_path"].endswith("converted.md")
    assert blocks["source_fingerprint"]
    assert manifest["source_fingerprint"] == blocks["source_fingerprint"]
    assert isinstance(blocks["blocks"], list)
    assert isinstance(manifest["rows"], list)
    assert len(blocks["blocks"]) == 1
    assert len(manifest["rows"]) == 1
    assert "@@BLOCK_START:IMAGE:id=" in converted
    assert "@@BLOCK_END:IMAGE:id=" in converted
    assert (tmp_path / "s2" / "assets" / "images" / "figure-1.png").exists()
