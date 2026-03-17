import json
from pathlib import Path
from dataclasses import dataclass

import docx
from docx.oxml.text.paragraph import CT_P
from docx.oxml.table import CT_Tbl
from docx.table import Table


@dataclass
class BlockStub:
    block_id: str
    block_type: str
    source_paragraph_index: int
    start_token: str
    end_token: str


def _load_allocations(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _blocks_json_from_allocations(
    allocations: list[dict], source_fingerprint: str
) -> dict:
    blocks = []
    for item in allocations:
        blocks.append(
            {
                "block_id": item["block_id"],
                "block_type": item["block_type"],
                "bundle_id": item["bundle_id"],
                "field_label": item["field_label"],
                "ownership_role": item["ownership_role"],
                "source_paragraph_index": item["source_paragraph_index"],
                "source_order_hint": item["source_order_hint"],
                "pre_context": item["pre_context"],
                "post_context": item["post_context"],
                "structural_summary": item["structural_summary"],
                "content_hash": item["content_hash"],
                "restore_strategy": item["restore_strategy"],
            }
        )

    return {
        "schema_version": "1",
        "source_fingerprint": source_fingerprint,
        "placeholder_family": "@@BLOCK_START/END:v1@@",
        "blocks": blocks,
    }


def _stub_tokens(allocations: list[dict]) -> list[BlockStub]:
    stubs = []
    for item in allocations:
        stubs.append(
            BlockStub(
                block_id=item["block_id"],
                block_type=item["block_type"],
                source_paragraph_index=item["source_paragraph_index"],
                start_token=item["start_token"],
                end_token=item["end_token"],
            )
        )
    return stubs


def _iterate_body(document):
    para_iter = iter(document.paragraphs)
    table_iter = iter(document.tables)
    for child in document.element.body:
        if isinstance(child, CT_P):
            para = next(para_iter)
            yield ("paragraph", para)
        elif isinstance(child, CT_Tbl):
            tbl = next(table_iter)
            yield ("table", tbl)


def materialize_stub_and_converter_input(
    doc_path: Path,
    allocations_path: Path,
    output_dir: Path,
    source_fingerprint: str,
) -> None:
    allocations = _load_allocations(allocations_path)
    stubs = _stub_tokens(allocations)

    # Create blocks.json
    blocks_json = _blocks_json_from_allocations(allocations, source_fingerprint)
    blocks_path = output_dir / "blocks.json"
    blocks_path.write_text(
        json.dumps(blocks_json, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Materialize stub markdown and converter-safe docx
    document = docx.Document(str(doc_path))
    stub_lines = []

    new_doc = docx.Document()

    # Map stub tokens by paragraph index
    stubs_by_para = {}
    for stub in stubs:
        stubs_by_para.setdefault(stub.source_paragraph_index, []).append(stub)

    para_index = 0
    for item_type, item in _iterate_body(document):
        if item_type == "paragraph":
            text = item.text.strip()
            if text:
                stub_lines.append(text)
                new_doc.add_paragraph(text)

            # Insert placeholder tokens after paragraph if any blocks here
            if para_index in stubs_by_para:
                for stub in stubs_by_para[para_index]:
                    stub_lines.append(stub.start_token)
                    stub_lines.append(stub.end_token)
                    new_doc.add_paragraph(stub.start_token)
                    new_doc.add_paragraph(stub.end_token)

            para_index += 1

        elif item_type == "table":
            # Insert placeholder tokens instead of table
            if para_index in stubs_by_para:
                for stub in stubs_by_para[para_index]:
                    stub_lines.append(stub.start_token)
                    stub_lines.append(stub.end_token)
                    new_doc.add_paragraph(stub.start_token)
                    new_doc.add_paragraph(stub.end_token)

            para_index += 1

    stub_path = output_dir / "content.stub.md"
    stub_path.write_text("\n".join(stub_lines), encoding="utf-8")

    converter_docx_path = output_dir / "converter_source.docx"
    new_doc.save(converter_docx_path)

    # Rewrite records
    rewrite_records = []
    for stub in stubs:
        rewrite_records.append(
            {
                "block_id": stub.block_id,
                "source_paragraph_index": stub.source_paragraph_index,
                "start_token": stub.start_token,
                "end_token": stub.end_token,
                "action": "insert_placeholder",
            }
        )

    rewrite_path = output_dir / "rewrite_records.json"
    rewrite_path.write_text(
        json.dumps(rewrite_records, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    doc_path = Path("D:/（数学—四上—冀教版）倍数与因数.docx")
    source_fingerprint = "72bb8a415de53777"
    output_dir = Path("outputs/s2")
    output_dir.mkdir(parents=True, exist_ok=True)

    allocations_path = output_dir / "block_allocations.json"
    materialize_stub_and_converter_input(
        doc_path, allocations_path, output_dir, source_fingerprint
    )
    print(f"Stub and converter source written under {output_dir}")
