from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Literal
import hashlib

import docx
from docx.document import Document
from docx.oxml.text.paragraph import CT_P
from docx.oxml.table import CT_Tbl
from docx.table import Table
from docx.text.paragraph import Paragraph

from docx2md.inventory.types import QuestionBundle, FieldLabel
from docx2md.inventory.image_attachment import find_inline_images


BLOCK_TYPE = Literal["image", "table", "other_risky"]
RESTORE_STRATEGY = Literal[
    "markdown_table",
    "html_table",
    "exported_image",
    "image_embed",
    "review_only",
]


@dataclass
class BlockAllocation:
    block_id: str
    block_type: BLOCK_TYPE
    bundle_id: str
    field_label: FieldLabel
    ownership_role: str
    source_paragraph_index: int
    source_order_hint: int
    pre_context: str
    post_context: str
    structural_summary: str
    content_hash: str
    restore_strategy: RESTORE_STRATEGY
    payload_ref: Optional[str] = None
    start_token: Optional[str] = None
    end_token: Optional[str] = None


def _stable_block_id(
    source_fingerprint: str, block_type: str, para_idx: int, order_hint: int
) -> str:
    raw = f"{source_fingerprint}:{block_type}:{para_idx}:{order_hint}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _ownership_from_field(field_label: FieldLabel) -> str:
    mapping = {
        "题干": "stem",
        "选项": "option",
        "参考答案": "analysis",
        "过程解析": "analysis",
        "题目类型": "decorative",
        "难度等级": "decorative",
    }
    return mapping.get(field_label, "decorative")


def _find_bundle_for_paragraph(
    bundles: list[QuestionBundle], para_idx: int
) -> Optional[QuestionBundle]:
    for bundle in bundles:
        start = bundle.start_paragraph_index or 0
        end = bundle.end_paragraph_index or 10**9
        if start <= para_idx <= end:
            return bundle
    return None


def _nearest_field_label(bundle: QuestionBundle, para_idx: int) -> FieldLabel:
    candidates = list(bundle.fields.values())
    if not candidates:
        return "题干"
    candidates.sort(key=lambda f: f.paragraph_index)
    chosen = candidates[0]
    for field in candidates:
        if field.paragraph_index <= para_idx:
            chosen = field
        else:
            break
    return chosen.label


def _context_windows(paragraphs: list[Paragraph], para_idx: int) -> tuple[str, str]:
    pre_text = ""
    post_text = ""
    if 0 <= para_idx < len(paragraphs):
        pre_text = paragraphs[para_idx].text[-50:]
        post_text = paragraphs[para_idx].text[:50]
    return pre_text, post_text


def _table_complexity(table: Table) -> RESTORE_STRATEGY:
    rows = len(table.rows)
    cols = len(table.columns)
    has_multiline = any("\n" in cell.text for row in table.rows for cell in row.cells)
    has_merge = False

    for row in table.rows:
        for cell in row.cells:
            tc = cell._tc
            if tc is None:
                continue
            if tc.xpath(
                ".//w:vMerge",
                namespaces={
                    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                },
            ):
                has_merge = True
            if tc.xpath(
                ".//w:gridSpan",
                namespaces={
                    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                },
            ):
                has_merge = True

    if has_merge and (rows > 10 or cols > 6):
        return "exported_image"
    if has_merge or has_multiline or rows > 10 or cols > 6:
        return "html_table"
    return "markdown_table"


def _table_summary(table: Table) -> str:
    if not table.rows:
        return ""
    first_row = table.rows[0]
    cells = [cell.text.strip() for cell in first_row.cells]
    return " | ".join(cells)[:80]


def iterate_body(document: Document):
    para_iter = iter(document.paragraphs)
    table_iter = iter(document.tables)

    for child in document.element.body:
        if isinstance(child, CT_P):
            para = next(para_iter)
            yield para
        elif isinstance(child, CT_Tbl):
            tbl = next(table_iter)
            yield tbl


def allocate_blocks(
    doc_path: Path,
    bundles: list[QuestionBundle],
    output_dir: Path,
    source_fingerprint: str,
) -> list[BlockAllocation]:
    document = docx.Document(str(doc_path))
    paragraphs = list(document.paragraphs)
    allocations: list[BlockAllocation] = []

    images = find_inline_images(document)
    for order_hint, image in enumerate(images):
        bundle = _find_bundle_for_paragraph(bundles, image.source_paragraph_index)
        if bundle is None:
            continue
        field_label = _nearest_field_label(bundle, image.source_paragraph_index)
        ownership_role = _ownership_from_field(field_label)
        pre_ctx, post_ctx = _context_windows(paragraphs, image.source_paragraph_index)
        block_id = _stable_block_id(
            source_fingerprint, "image", image.source_paragraph_index, order_hint
        )
        start_token = f"@@BLOCK_START:IMAGE:id={block_id}:v1@@"
        end_token = f"@@BLOCK_END:IMAGE:id={block_id}:v1@@"
        content_hash = hashlib.sha256(
            (image.blip_id or image.image_id).encode("utf-8")
        ).hexdigest()[:16]

        payload_ref = None
        if image.blip_id and image.blip_id in document.part.related_parts:
            part = document.part.related_parts[image.blip_id]
            suffix = Path(str(part.partname)).suffix
            ext = suffix if suffix else ".bin"
            image_name = f"{block_id}{ext}"
            out_path = output_dir / "images" / image_name
            out_path.write_bytes(part.blob)
            payload_ref = str(out_path)

        allocations.append(
            BlockAllocation(
                block_id=block_id,
                block_type="image",
                bundle_id=bundle.bundle_id,
                field_label=field_label,
                ownership_role=ownership_role,
                source_paragraph_index=image.source_paragraph_index,
                source_order_hint=order_hint,
                pre_context=pre_ctx,
                post_context=post_ctx,
                structural_summary=image.local_context_before[:80],
                content_hash=content_hash,
                restore_strategy="image_embed",
                payload_ref=payload_ref,
                start_token=start_token,
                end_token=end_token,
            )
        )

    table_idx = 0
    for item in iterate_body(document):
        if isinstance(item, Table):
            para_idx = len(paragraphs) + table_idx
            table_idx += 1
            bundle = _find_bundle_for_paragraph(bundles, para_idx)
            if bundle is None:
                continue
            field_label = _nearest_field_label(bundle, para_idx)
            ownership_role = _ownership_from_field(field_label)
            pre_ctx, post_ctx = _context_windows(
                paragraphs, min(para_idx, len(paragraphs) - 1)
            )
            block_id = _stable_block_id(
                source_fingerprint, "table", para_idx, table_idx
            )
            start_token = f"@@BLOCK_START:TABLE:id={block_id}:v1@@"
            end_token = f"@@BLOCK_END:TABLE:id={block_id}:v1@@"
            restore_strategy = _table_complexity(item)
            summary = _table_summary(item)
            content_hash = hashlib.sha256(summary.encode("utf-8")).hexdigest()[:16]

            payload_ref = None
            if restore_strategy in ("html_table", "exported_image"):
                table_name = f"{block_id}.txt"
                out_path = output_dir / "tables" / table_name
                out_path.write_text(summary, encoding="utf-8")
                payload_ref = str(out_path)

            allocations.append(
                BlockAllocation(
                    block_id=block_id,
                    block_type="table",
                    bundle_id=bundle.bundle_id,
                    field_label=field_label,
                    ownership_role=ownership_role,
                    source_paragraph_index=para_idx,
                    source_order_hint=table_idx,
                    pre_context=pre_ctx,
                    post_context=post_ctx,
                    structural_summary=summary,
                    content_hash=content_hash,
                    restore_strategy=restore_strategy,
                    payload_ref=payload_ref,
                    start_token=start_token,
                    end_token=end_token,
                )
            )

    return allocations
