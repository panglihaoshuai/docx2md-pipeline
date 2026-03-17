from pathlib import Path
import docx

from .parser import parse_docx
from .image_attachment import process_images_and_validate, find_inline_images
from .types import ParseResult


def verify_s1(doc_path: Path) -> dict[str, object]:
    """Run S1 verification checks."""
    # Run twice to verify determinism
    result1 = run_inventory(doc_path)
    result2 = run_inventory(doc_path)

    checks = {}

    # Check 1: bundle count stable
    checks["bundle_count_stable"] = len(result1.bundles) == len(result2.bundles)
    checks["bundle_count"] = len(result1.bundles)

    # Check 2: no silent field drops
    # Count bundles with all required fields
    from .types import FIELD_ORDER

    complete_bundles = sum(
        1 for b in result1.bundles if all(f in b.fields for f in FIELD_ORDER)
    )
    incomplete_bundles = len(result1.bundles) - complete_bundles
    checks["complete_bundles"] = complete_bundles
    checks["incomplete_bundles"] = incomplete_bundles
    checks["no_silent_field_drops"] = incomplete_bundles == 0 or all(
        d.severity != "fail" for d in result1.defects
    )

    # Check 3: no unattached image without defect
    document = docx.Document(str(doc_path))
    images_found = len(find_inline_images(document))
    attached_images = sum(len(b.bundle_images) for b in result1.bundles)
    unattached_images = max(images_found - attached_images, 0)
    image_defects = [d for d in result1.defects if d.defect_code == "ASSET_LOSS"]
    checks["images_found"] = images_found
    checks["attached_images"] = attached_images
    checks["unattached_images"] = unattached_images
    checks["image_defects_recorded"] = len(image_defects)
    checks["no_unattached_without_defect"] = (
        images_found == 0 or unattached_images == 0 or len(image_defects) > 0
    )

    # Overall gate
    checks["gate_pass"] = all(
        [
            checks["bundle_count_stable"],
            checks["no_silent_field_drops"],
            checks["no_unattached_without_defect"],
        ]
    )

    return checks


def run_inventory(doc_path: Path) -> ParseResult:
    parse_result = parse_docx(doc_path)
    bundles, defects = process_images_and_validate(doc_path, parse_result)
    parse_result.bundles = bundles
    parse_result.defects = defects
    return parse_result


if __name__ == "__main__":
    doc_path = Path("D:/（数学—四上—冀教版）倍数与因数.docx")
    results = verify_s1(doc_path)

    print("S1 Verification Results:")
    print(
        f"  Bundle count stable: {results['bundle_count_stable']} ({results['bundle_count']} bundles)"
    )
    print(f"  Complete bundles: {results['complete_bundles']}")
    print(f"  Incomplete bundles: {results['incomplete_bundles']}")
    print(f"  No silent field drops: {results['no_silent_field_drops']}")
    print(f"  Unattached images: {results['unattached_images']}")
    print(f"  Image defects recorded: {results['image_defects_recorded']}")
    print(f"  No unattached without defect: {results['no_unattached_without_defect']}")
    print(f"\n  GATE PASS: {results['gate_pass']}")
