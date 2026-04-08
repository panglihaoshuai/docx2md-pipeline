import json
from pathlib import Path


def test_fixture_manifest_exists_and_covers_required_pdf_classes() -> None:
    manifest_path = Path("tests/fixtures/fixture_manifest.json")
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sample_ids = {item["id"] for item in manifest["samples"]}

    assert "sample-docx-basic" in sample_ids
    assert "sample-pdf-digital" in sample_ids
    assert "sample-pdf-table" in sample_ids
    assert "sample-pdf-formula" in sample_ids
    assert "sample-pdf-scanned" in sample_ids
    assert "sample-pdf-invalid" in sample_ids
