from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZipFile

import lxml.etree as etree

from .pdf_adapter import _formula_block, _manifest_row, _write_formula_payload

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
}


@dataclass(frozen=True)
class FormulaOccurrence:
    text: str
    restore_strategy: str
    paragraph_index: int


def _formula_block_id(
    source_fingerprint: str, order_hint: int, formula_text: str
) -> str:
    return hashlib.sha256(
        f"{source_fingerprint}:docx_formula:{order_hint}:{formula_text}".encode("utf-8")
    ).hexdigest()[:16]


def extract_formula_occurrences_from_document_xml(
    xml_bytes: bytes,
) -> list[FormulaOccurrence]:
    root = etree.fromstring(xml_bytes)
    occurrences: list[FormulaOccurrence] = []

    for para_idx, paragraph in enumerate(root.xpath(".//w:body/w:p", namespaces=NS)):
        normal_text = "".join(
            paragraph.xpath(
                ".//w:t[not(ancestor::m:oMath) and not(ancestor::m:oMathPara)]/text()",
                namespaces=NS,
            )
        ).strip()
        strategy = "latex_inline" if normal_text else "latex_block"
        for node in paragraph.xpath(
            ".//m:oMathPara[not(ancestor::m:oMathPara) and not(ancestor::m:oMath)] | .//m:oMath[not(ancestor::m:oMathPara) and not(ancestor::m:oMath)]",
            namespaces=NS,
        ):
            formula_text = "".join(node.xpath(".//m:t/text()", namespaces=NS)).strip()
            if formula_text:
                occurrences.append(
                    FormulaOccurrence(
                        text=formula_text,
                        restore_strategy=strategy,
                        paragraph_index=para_idx,
                    )
                )
    return occurrences


def extract_docx_formula_occurrences(doc_path: Path) -> list[FormulaOccurrence]:
    with ZipFile(doc_path) as archive:
        xml_bytes = archive.read("word/document.xml")
    return extract_formula_occurrences_from_document_xml(xml_bytes)


def apply_formula_occurrences(
    converted_path: Path,
    blocks_path: Path,
    manifest_path: Path,
    rewrite_audit_path: Path,
    formulas_dir: Path,
    occurrences: list[FormulaOccurrence],
) -> None:
    if not occurrences:
        return

    converted_md = converted_path.read_text(encoding="utf-8")
    blocks = json.loads(blocks_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rewrite_audit = json.loads(rewrite_audit_path.read_text(encoding="utf-8"))
    source_fingerprint = str(blocks["source_fingerprint"])

    formulas_dir.mkdir(parents=True, exist_ok=True)
    order_hint = len(blocks.get("blocks", []))

    for occurrence in occurrences:
        formula_text = occurrence.text.strip()
        if not formula_text:
            continue
        block_id = _formula_block_id(source_fingerprint, order_hint, formula_text)
        payload_path = _write_formula_payload(formulas_dir, block_id, formula_text)
        block = _formula_block(
            block_id,
            formula_text,
            order_hint,
            occurrence.restore_strategy,
        )
        row = _manifest_row(
            block_id,
            payload_path,
            "FORMULA",
            occurrence.restore_strategy,
        )
        blocks["blocks"].append(block)
        manifest["rows"].append(row)

        start_token = row["start_token"]
        end_token = row["end_token"]
        if occurrence.restore_strategy == "latex_block":
            placeholder = f"{start_token}\n{end_token}"
            pattern = re.compile(rf"(?m)^[ \t]*{re.escape(formula_text)}[ \t]*$")
            if pattern.search(converted_md):
                converted_md = pattern.sub(placeholder, converted_md, count=1)
            else:
                converted_md = converted_md.rstrip() + "\n\n" + placeholder + "\n"
        else:
            placeholder = f"{start_token}{end_token}"
            pattern = re.compile(re.escape(formula_text))
            if pattern.search(converted_md):
                converted_md = pattern.sub(placeholder, converted_md, count=1)
            else:
                converted_md = (
                    converted_md.rstrip()
                    + "\n\n"
                    + f"{start_token}\n{end_token}"
                    + "\n"
                )

        order_hint += 1

    rewrite_audit["blocks_count"] = len(blocks["blocks"])
    rewrite_audit["allocations_count"] = len(manifest["rows"])
    rewrite_audit["placeholder_pair_count"] = len(manifest["rows"])

    converted_path.write_text(converted_md, encoding="utf-8")
    blocks_path.write_text(
        json.dumps(blocks, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    rewrite_audit_path.write_text(
        json.dumps(rewrite_audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )
