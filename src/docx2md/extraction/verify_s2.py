import json
from pathlib import Path


def verify_s2(output_dir: Path) -> dict[str, object]:
    checks: dict[str, object] = {}

    allocations = json.loads(
        (output_dir / "block_allocations.json").read_text(encoding="utf-8")
    )
    blocks = json.loads((output_dir / "blocks.json").read_text(encoding="utf-8"))
    manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
    audit = json.loads((output_dir / "rewrite_audit.json").read_text(encoding="utf-8"))

    allocations_count = len(allocations)
    blocks_count = len(blocks.get("blocks", []))
    manifest_count = len(manifest.get("rows", []))

    checks["allocations_count"] = allocations_count
    checks["blocks_count"] = blocks_count
    checks["manifest_count"] = manifest_count
    checks["counts_match"] = allocations_count == blocks_count == manifest_count

    # Ensure payload refs exist if present
    missing_payloads = 0
    for row in manifest.get("rows", []):
        payload_ref = row.get("payload_ref")
        if payload_ref:
            if not Path(payload_ref).exists():
                missing_payloads += 1

    checks["missing_payloads"] = missing_payloads
    checks["payloads_ok"] = missing_payloads == 0

    checks["stub_exists"] = (output_dir / "content.stub.md").exists()
    checks["converter_input_exists"] = (output_dir / "converter_source.docx").exists()

    checks["audit_blocks_count_match"] = audit.get("blocks_count") == blocks_count
    checks["audit_allocations_match"] = (
        audit.get("allocations_count") == allocations_count
    )

    checks["gate_pass"] = all(
        [
            checks["counts_match"],
            checks["payloads_ok"],
            checks["stub_exists"],
            checks["converter_input_exists"],
            checks["audit_blocks_count_match"],
            checks["audit_allocations_match"],
        ]
    )

    return checks


if __name__ == "__main__":
    output_dir = Path("outputs/s2")
    results = verify_s2(output_dir)
    print("S2 Verification Results:")
    for k, v in results.items():
        print(f"  {k}: {v}")
