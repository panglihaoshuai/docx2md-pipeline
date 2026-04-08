import json
from pathlib import Path


def test_pdf_adapter_converts_markdown_table_to_table_placeholder(
    tmp_path: Path,
) -> None:
    from src.docx2md.conversion.pdf_adapter import adapt_pdf_outputs
    from src.docx2md.restoration.s3_restore import restore_markdown

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    markdown_path = raw_dir / "sample.md"
    markdown_path.write_text(
        "# Title\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n",
        encoding="utf-8",
    )
    json_path = raw_dir / "sample.json"
    json_path.write_text("{}", encoding="utf-8")

    adapt_pdf_outputs(
        pdf_path, markdown_path, json_path, raw_dir, tmp_path / "s2", tmp_path / "s3"
    )

    blocks = json.loads((tmp_path / "s2" / "blocks.json").read_text(encoding="utf-8"))
    manifest = json.loads(
        (tmp_path / "s2" / "manifest.json").read_text(encoding="utf-8")
    )
    converted = (tmp_path / "s3" / "converted.md").read_text(encoding="utf-8")

    assert any(block["block_type"] == "table" for block in blocks["blocks"])
    assert any(
        row["resolved_restore_strategy"] == "markdown_table" for row in manifest["rows"]
    )
    assert "@@BLOCK_START:TABLE:id=" in converted
    assert "@@BLOCK_END:TABLE:id=" in converted

    restore_markdown(
        tmp_path / "s3" / "converted.md",
        tmp_path / "s2" / "blocks.json",
        tmp_path / "s2" / "manifest.json",
        tmp_path / "s3" / "restored.md",
        tmp_path / "s3" / "diag.json",
    )
    restored = (tmp_path / "s3" / "restored.md").read_text(encoding="utf-8")
    assert "| A | B |" in restored
    assert "| 1 | 2 |" in restored


def test_pdf_adapter_tracks_formula_blocks_without_rewriting_formula_text(
    tmp_path: Path,
) -> None:
    from src.docx2md.conversion.pdf_adapter import adapt_pdf_outputs

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    markdown_path = raw_dir / "sample.md"
    markdown_path.write_text("# Math\n\nInline formula section.\n", encoding="utf-8")
    json_path = raw_dir / "sample.json"
    json_path.write_text(
        json.dumps(
            {
                "kids": [
                    {"type": "formula", "content": "x^2+y^2=z^2"},
                    {"type": "formula", "content": "\\int_0^1 x^2 dx"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    adapt_pdf_outputs(
        pdf_path, markdown_path, json_path, raw_dir, tmp_path / "s2", tmp_path / "s3"
    )

    blocks = json.loads((tmp_path / "s2" / "blocks.json").read_text(encoding="utf-8"))
    converted = (tmp_path / "s3" / "converted.md").read_text(encoding="utf-8")

    risky_blocks = [b for b in blocks["blocks"] if b["block_type"] == "other_risky"]
    assert len(risky_blocks) == 2
    assert any("x^2+y^2=z^2" in block["structural_summary"] for block in risky_blocks)
    assert any(
        "\\int_0^1 x^2 dx" in block["structural_summary"] for block in risky_blocks
    )
    assert "Inline formula section." in converted


def test_pdf_adapter_restores_inline_and_block_formulas_from_json(
    tmp_path: Path,
) -> None:
    from src.docx2md.conversion.pdf_adapter import adapt_pdf_outputs
    from src.docx2md.restoration.s3_restore import restore_markdown

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    markdown_path = raw_dir / "sample.md"
    markdown_path.write_text(
        "# Math\n\nEquation x^2+y^2=z^2 in text.\n\n\\int_0^1 x^2 dx\n",
        encoding="utf-8",
    )
    json_path = raw_dir / "sample.json"
    json_path.write_text(
        json.dumps(
            {
                "kids": [
                    {"type": "formula", "content": "x^2+y^2=z^2"},
                    {"type": "formula", "content": "\\int_0^1 x^2 dx"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    adapt_pdf_outputs(
        pdf_path, markdown_path, json_path, raw_dir, tmp_path / "s2", tmp_path / "s3"
    )

    restore_markdown(
        tmp_path / "s3" / "converted.md",
        tmp_path / "s2" / "blocks.json",
        tmp_path / "s2" / "manifest.json",
        tmp_path / "s3" / "restored.md",
        tmp_path / "s3" / "diag.json",
    )
    restored = (tmp_path / "s3" / "restored.md").read_text(encoding="utf-8")

    assert "Equation $x^2+y^2=z^2$ in text." in restored
    assert "$$\\int_0^1 x^2 dx$$" in restored
    assert "Equation " in restored


def test_pdf_adapter_ingests_json_table_nodes_and_restores_table(
    tmp_path: Path,
) -> None:
    from src.docx2md.conversion.pdf_adapter import adapt_pdf_outputs
    from src.docx2md.restoration.s3_restore import restore_markdown

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    markdown_path = raw_dir / "sample.md"
    markdown_path.write_text("# JSON Table\n\nBody text.\n", encoding="utf-8")
    json_path = raw_dir / "sample.json"
    json_path.write_text(
        json.dumps(
            {
                "kids": [
                    {
                        "type": "table",
                        "rows": [
                            {
                                "type": "table row",
                                "row number": 0,
                                "cells": [
                                    {
                                        "column number": 0,
                                        "row number": 0,
                                        "kids": [{"content": "A"}],
                                    },
                                    {
                                        "column number": 1,
                                        "row number": 0,
                                        "kids": [{"content": "B"}],
                                    },
                                ],
                            },
                            {
                                "type": "table row",
                                "row number": 1,
                                "cells": [
                                    {
                                        "column number": 0,
                                        "row number": 1,
                                        "kids": [{"content": "1"}],
                                    },
                                    {
                                        "column number": 1,
                                        "row number": 1,
                                        "kids": [{"content": "2"}],
                                    },
                                ],
                            },
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    adapt_pdf_outputs(
        pdf_path, markdown_path, json_path, raw_dir, tmp_path / "s2", tmp_path / "s3"
    )

    blocks = json.loads((tmp_path / "s2" / "blocks.json").read_text(encoding="utf-8"))
    manifest = json.loads(
        (tmp_path / "s2" / "manifest.json").read_text(encoding="utf-8")
    )
    converted = (tmp_path / "s3" / "converted.md").read_text(encoding="utf-8")

    assert any(block["block_type"] == "table" for block in blocks["blocks"])
    assert any(
        row["resolved_restore_strategy"] == "markdown_table" for row in manifest["rows"]
    )
    assert "@@BLOCK_START:TABLE:id=" in converted

    restore_markdown(
        tmp_path / "s3" / "converted.md",
        tmp_path / "s2" / "blocks.json",
        tmp_path / "s2" / "manifest.json",
        tmp_path / "s3" / "restored.md",
        tmp_path / "s3" / "diag.json",
    )
    restored = (tmp_path / "s3" / "restored.md").read_text(encoding="utf-8")
    assert "| A | B |" in restored
    assert "| 1 | 2 |" in restored
