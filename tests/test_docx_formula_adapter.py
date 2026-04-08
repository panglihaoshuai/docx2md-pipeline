from pathlib import Path
import json


def test_extract_formula_occurrences_from_document_xml() -> None:
    from src.docx2md.conversion.docx_formula_adapter import (
        extract_formula_occurrences_from_document_xml,
    )

    xml = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">
      <w:body>
        <w:p>
          <w:r><w:t>Equation </w:t></w:r>
          <m:oMath><m:r><m:t>x^2+y^2=z^2</m:t></m:r></m:oMath>
          <w:r><w:t> in text.</w:t></w:r>
        </w:p>
        <w:p>
          <m:oMathPara><m:oMath><m:r><m:t>\\int_0^1 x^2 dx</m:t></m:r></m:oMath></m:oMathPara>
        </w:p>
      </w:body>
    </w:document>"""

    occurrences = extract_formula_occurrences_from_document_xml(xml)

    assert [(o.text, o.restore_strategy) for o in occurrences] == [
        ("x^2+y^2=z^2", "latex_inline"),
        (r"\int_0^1 x^2 dx", "latex_block"),
    ]


def test_apply_formula_occurrences_rewrites_md_and_manifest(tmp_path: Path) -> None:
    from src.docx2md.conversion.docx_formula_adapter import (
        FormulaOccurrence,
        apply_formula_occurrences,
    )
    from src.docx2md.restoration.s3_restore import restore_markdown

    converted = tmp_path / "converted.md"
    converted.write_text(
        "Equation x^2+y^2=z^2 in text.\n\n\\int_0^1 x^2 dx\n",
        encoding="utf-8",
    )
    blocks_path = tmp_path / "blocks.json"
    manifest_path = tmp_path / "manifest.json"
    rewrite_audit_path = tmp_path / "rewrite_audit.json"
    blocks_path.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "source_fingerprint": "abc123",
                "placeholder_family": "@@BLOCK_START/END:v1@@",
                "blocks": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    manifest_path.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "source_fingerprint": "abc123",
                "blocks_fingerprint": "abc123",
                "run_id": "run_1",
                "converter_profile": "markitdown",
                "converter_input_ref": "sample.docx",
                "rows": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    rewrite_audit_path.write_text(
        json.dumps(
            {
                "schema_version": "1",
                "source_fingerprint": "abc123",
                "blocks_count": 0,
                "allocations_count": 0,
                "placeholder_pair_count": 0,
                "stub_path": str(converted),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    apply_formula_occurrences(
        converted_path=converted,
        blocks_path=blocks_path,
        manifest_path=manifest_path,
        rewrite_audit_path=rewrite_audit_path,
        formulas_dir=tmp_path / "formulas",
        occurrences=[
            FormulaOccurrence("x^2+y^2=z^2", "latex_inline", 0),
            FormulaOccurrence(r"\int_0^1 x^2 dx", "latex_block", 1),
        ],
    )

    restore_markdown(
        converted,
        blocks_path,
        manifest_path,
        tmp_path / "restored.md",
        tmp_path / "diag.json",
    )
    restored = (tmp_path / "restored.md").read_text(encoding="utf-8")
    assert "Equation $x^2+y^2=z^2$ in text." in restored
    assert "$$\n\\int_0^1 x^2 dx\n$$" in restored
