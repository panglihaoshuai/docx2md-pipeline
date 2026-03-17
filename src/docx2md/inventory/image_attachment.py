from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path

import docx
from docx.document import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import _Cell, Table
from docx.text.paragraph import Paragraph

from .types import (
    RawImageRef,
    ParseDefect,
    QuestionBundle,
    ParseResult,
)


def find_inline_images(document: Document) -> list[RawImageRef]:
    """Find all inline images in the document."""
    images = []
    image_counter = 0

    for para_idx, para in enumerate(document.paragraphs):
        # Check for inline images in runs
        for run in para.runs:
            # Check runs for pictures
            if hasattr(run, "_element"):
                # Check for pictures/blips in the run
                for drawing in run._element.findall(
                    ".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}drawing"
                ):
                    blips = drawing.findall(
                        ".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip"
                    )

                    if not blips:
                        image_counter += 1
                        text_before = para.text[:50] if para.text else ""
                        text_after = para.text[-50:] if para.text else ""
                        images.append(
                            RawImageRef(
                                image_id=f"img_{image_counter:03d}",
                                source_paragraph_index=para_idx,
                                local_context_before=text_before,
                                local_context_after=text_after,
                                embedded=True,
                                blip_id=None,
                            )
                        )
                        continue

                    for blip in blips:
                        image_id = blip.get(
                            "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
                        )
                        image_counter += 1

                        text_before = para.text[:50] if para.text else ""
                        text_after = para.text[-50:] if para.text else ""

                        images.append(
                            RawImageRef(
                                image_id=f"img_{image_counter:03d}",
                                source_paragraph_index=para_idx,
                                local_context_before=text_before,
                                local_context_after=text_after,
                                embedded=True,
                                blip_id=image_id,
                            )
                        )

    return images


def attach_images_to_bundles(
    bundles: list[QuestionBundle],
    images: list[RawImageRef],
) -> tuple[list[QuestionBundle], list[ParseDefect]]:
    """Attach images to bundles based on paragraph index proximity."""
    defects = []

    for image in images:
        attached = False

        # Find the bundle whose paragraph range contains this image
        for bundle in bundles:
            start = bundle.start_paragraph_index or 0
            end = bundle.end_paragraph_index or float("inf")

            if start <= image.source_paragraph_index <= end:
                bundle.bundle_images.append(image)
                attached = True
                break

        if not attached:
            # Image not attached to any bundle - create defect
            defects.append(
                ParseDefect(
                    defect_code="ASSET_LOSS",
                    severity="hold",
                    description=f"Image at para {image.source_paragraph_index} not attached to any bundle",
                    block_id=image.image_id,
                    evidence=f"context: {image.local_context_before[:30]}",
                )
            )

    return bundles, defects


def validate_bundle_integrity(
    bundles: list[QuestionBundle],
) -> list[ParseDefect]:
    """Validate bundle integrity and create defect records for issues."""
    defects = []

    # Check for bundle drift (bundles out of order)
    for i in range(1, len(bundles)):
        prev_end = bundles[i - 1].end_paragraph_index or 0
        curr_start = bundles[i].start_paragraph_index or float("inf")

        if curr_start <= prev_end:
            defects.append(
                ParseDefect(
                    defect_code="BUNDLE_DRIFT",
                    severity="fail",
                    description=f"Bundle {bundles[i].bundle_id} overlaps with previous bundle",
                    bundle_id=bundles[i].bundle_id,
                    evidence=f"prev_end={prev_end}, curr_start={curr_start}",
                )
            )

    # Check for empty bundles
    for bundle in bundles:
        if not bundle.fields:
            defects.append(
                ParseDefect(
                    defect_code="FIELD_MISSING_OUTPUT",
                    severity="hold",
                    description=f"Bundle {bundle.bundle_id} has no fields",
                    bundle_id=bundle.bundle_id,
                )
            )

    return defects


def process_images_and_validate(
    doc_path: Path,
    parse_result: ParseResult,
) -> tuple[list[QuestionBundle], list[ParseDefect]]:
    """Main entry point for image attachment and validation."""
    document = docx.Document(str(doc_path))

    # Find all images
    images = find_inline_images(document)

    # Attach images to bundles
    bundles, image_defects = attach_images_to_bundles(parse_result.bundles, images)

    # Validate bundle integrity
    integrity_defects = validate_bundle_integrity(bundles)

    all_defects = parse_result.defects + image_defects + integrity_defects

    return bundles, all_defects
