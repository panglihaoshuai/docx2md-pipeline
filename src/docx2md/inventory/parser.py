from dataclasses import dataclass, field
from typing import Iterator, Optional, Callable
from pathlib import Path

import docx
from docx.document import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .types import (
    FieldLabel,
    FIELD_ORDER,
    FieldContent,
    QuestionBundle,
    ParseDefect,
    ParseResult,
)


def compute_fingerprint(doc_path: Path) -> str:
    import hashlib

    stat = doc_path.stat()
    content = f"{doc_path.name}{stat.st_size}{stat.st_mtime}".encode()
    return hashlib.sha256(content).hexdigest()[:16]


class OrderedParagraphIterator:
    def __init__(self, document: Document):
        self.document = document
        self._index = 0

    def __iter__(self):
        for para in self.document.paragraphs:
            yield para, self._index
            self._index += 1

        for table in self.document.tables:
            yield table, self._index
            self._index += 1

    def __len__(self):
        return len(self.document.paragraphs) + len(self.document.tables)


def is_field_label(text: str) -> Optional[FieldLabel]:
    text = text.strip()
    for label in FIELD_ORDER:
        bracket_label = f"【{label}】"
        if bracket_label in text:
            return label
        if text.startswith(label + "："):
            return label
        if text.startswith(label):
            return label
    return None


def extract_field_value(paragraph: Paragraph) -> str:
    text = paragraph.text.strip()
    for label in FIELD_ORDER:
        bracket_label = f"【{label}】"
        if bracket_label in text:
            return text.split(bracket_label, 1)[-1].strip()
        if text.startswith(label + "："):
            return text[len(label) + 1 :].strip()
        if text.startswith(label):
            return text[len(label) :].strip()
    return text


class BundleAssembler:
    def __init__(self):
        self.bundles: list[QuestionBundle] = []
        self.current_bundle: Optional[QuestionBundle] = None
        self.bundle_counter = 0
        self.field_index_in_bundle = 0

    def start_new_bundle(self, paragraph_index: int) -> QuestionBundle:
        self.bundle_counter += 1
        bundle = QuestionBundle(
            bundle_id=f"bundle_{self.bundle_counter:03d}",
            order=self.bundle_counter - 1,
            start_paragraph_index=paragraph_index,
        )
        self.current_bundle = bundle
        self.field_index_in_bundle = 0
        return bundle

    def add_field(self, label: FieldLabel, text: str, paragraph_index: int) -> None:
        if self.current_bundle is None:
            self.current_bundle = self.start_new_bundle(paragraph_index)

        bundle = self.current_bundle
        if bundle is None:
            raise RuntimeError("Bundle should exist after start_new_bundle")

        content = FieldContent(
            label=label,
            text=text,
            paragraph_index=paragraph_index,
            field_order_index=self.field_index_in_bundle,
        )
        bundle.fields[label] = content
        bundle.field_order_seen.append(label)
        self.field_index_in_bundle += 1

    def close_bundle(self, paragraph_index: int) -> None:
        if self.current_bundle:
            self.current_bundle.end_paragraph_index = paragraph_index
            self.bundles.append(self.current_bundle)
            self.current_bundle = None

    def finalize(self) -> list[QuestionBundle]:
        if self.current_bundle:
            self.close_bundle(len(self.bundles) + 1)
        return self.bundles


def parse_docx(doc_path: Path) -> ParseResult:
    doc = docx.Document(str(doc_path))
    iterator = OrderedParagraphIterator(doc)
    assembler = BundleAssembler()
    defects = []

    in_bundle = False

    for item, idx in iterator:
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if not text:
                continue

            field_label = is_field_label(text)

            if field_label:
                value = extract_field_value(item)
                assembler.add_field(field_label, value, idx)
                in_bundle = True
            elif in_bundle:
                if len(text) > 2:
                    for label in FIELD_ORDER:
                        if label in text[:10]:
                            break
                    else:
                        in_bundle = False
                        assembler.close_bundle(idx)

        elif isinstance(item, Table):
            pass

    bundles = assembler.finalize()

    bundle_ids = set()
    for bundle in bundles:
        if bundle.bundle_id in bundle_ids:
            defects.append(
                ParseDefect(
                    defect_code="BLOCK_ID_DUPLICATE",
                    severity="fail",
                    description=f"Duplicate bundle ID: {bundle.bundle_id}",
                    bundle_id=bundle.bundle_id,
                )
            )
        bundle_ids.add(bundle.bundle_id)

    for bundle in bundles:
        for required_field in FIELD_ORDER:
            if required_field not in bundle.fields:
                defects.append(
                    ParseDefect(
                        defect_code="FIELD_MISSING_OUTPUT",
                        severity="hold",
                        description=f"Missing required field: {required_field}",
                        bundle_id=bundle.bundle_id,
                    )
                )

    return ParseResult(
        bundles=bundles,
        defects=defects,
        total_paragraphs=len(doc.paragraphs),
        source_fingerprint=compute_fingerprint(doc_path),
    )
