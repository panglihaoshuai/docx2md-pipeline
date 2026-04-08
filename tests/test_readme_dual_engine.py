from pathlib import Path


def test_readme_mentions_dual_engine_setup_and_troubleshooting() -> None:
    content = Path("README.md").read_text(encoding="utf-8")

    assert "PDF" in content
    assert "DOCX" in content
    assert "Java" in content
    assert "OCR" in content
    assert "hybrid" in content.lower()
    assert "troubleshooting" in content.lower() or "故障排查" in content
