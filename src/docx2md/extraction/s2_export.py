import json
from dataclasses import asdict
from pathlib import Path

from ..inventory.parser import parse_docx
from ..inventory.image_attachment import process_images_and_validate
from .allocator import allocate_blocks


def run_s2_1(doc_path: Path, output_dir: Path) -> list[dict]:
    parse_result = parse_docx(doc_path)
    bundles, defects = process_images_and_validate(doc_path, parse_result)
    parse_result.bundles = bundles
    parse_result.defects = defects

    allocations = allocate_blocks(
        doc_path, bundles, output_dir, parse_result.source_fingerprint
    )

    allocation_dicts = [asdict(a) for a in allocations]
    return allocation_dicts


if __name__ == "__main__":
    doc_path = Path("D:/（数学—四上—冀教版）倍数与因数.docx")
    output_dir = Path("outputs/s2/assets")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "images").mkdir(parents=True, exist_ok=True)
    (output_dir / "tables").mkdir(parents=True, exist_ok=True)

    allocations = run_s2_1(doc_path, output_dir)

    out_json = Path("outputs/s2/block_allocations.json")
    out_json.write_text(
        json.dumps(allocations, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Allocations written: {out_json} ({len(allocations)} blocks)")
