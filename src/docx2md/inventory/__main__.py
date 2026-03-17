import json
from pathlib import Path
from dataclasses import asdict

from .parser import parse_docx
from .image_attachment import process_images_and_validate
from .types import ParseResult


def run_s1_inventory(doc_path: Path) -> ParseResult:
    """Run full S1 inventory pipeline."""
    # Step 1: Parse docx into bundles
    parse_result = parse_docx(doc_path)

    # Step 2: Attach images and validate
    bundles, all_defects = process_images_and_validate(doc_path, parse_result)

    # Update parse result
    parse_result.bundles = bundles
    parse_result.defects = all_defects

    return parse_result


def export_debug_snapshot(parse_result: ParseResult, output_path: Path) -> None:
    """Export debug snapshot for inspection."""
    snapshot = {
        "total_paragraphs": parse_result.total_paragraphs,
        "source_fingerprint": parse_result.source_fingerprint,
        "bundle_count": len(parse_result.bundles),
        "defect_count": len(parse_result.defects),
        "bundles": [
            {
                "bundle_id": b.bundle_id,
                "order": b.order,
                "field_order_seen": b.field_order_seen,
                "field_count": len(b.fields),
                "image_count": len(b.bundle_images),
                "start_para": b.start_paragraph_index,
                "end_para": b.end_paragraph_index,
            }
            for b in parse_result.bundles
        ],
        "defects": [
            {
                "code": d.defect_code,
                "severity": d.severity,
                "description": d.description,
                "bundle_id": d.bundle_id,
            }
            for d in parse_result.defects[:50]  # First 50 defects
        ],
    }

    output_path.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    doc_path = Path("D:/（数学—四上—冀教版）倍数与因数.docx")
    result = run_s1_inventory(doc_path)

    print(f"S1 Inventory Results:")
    print(f"  Bundles: {len(result.bundles)}")
    print(f"  Defects: {len(result.defects)}")
    print(f"  Fingerprint: {result.source_fingerprint}")

    # Export debug snapshot
    output_dir = Path("outputs")
    output_dir.mkdir(exist_ok=True)
    export_debug_snapshot(result, output_dir / "s1_debug_snapshot.json")
    print(f"  Debug snapshot: {output_dir / 's1_debug_snapshot.json'}")
