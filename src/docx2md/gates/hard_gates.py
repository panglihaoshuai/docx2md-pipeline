import json
from pathlib import Path


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate_hard_gates(
    blocks_path: Path,
    manifest_path: Path,
    integrity_path: Path,
    output_path: Path,
) -> dict:
    blocks = _load_json(blocks_path)
    manifest = _load_json(manifest_path)
    integrity = _load_json(integrity_path)

    failures = []

    # Source fingerprint consistency
    if blocks.get("source_fingerprint") != manifest.get("source_fingerprint"):
        failures.append("SOURCE_FINGERPRINT_MISMATCH")
    if blocks.get("source_fingerprint") != integrity.get("source_fingerprint"):
        failures.append("SOURCE_FINGERPRINT_MISMATCH")

    # Blocks/manifest divergence on identity
    block_ids = {b["block_id"] for b in blocks.get("blocks", [])}
    manifest_ids = {r["block_id"] for r in manifest.get("rows", [])}
    if block_ids != manifest_ids:
        failures.append("BLOCKS_MANIFEST_DIVERGENCE")

    # Defects with fail severity
    for defect in integrity.get("defects", []):
        if defect.get("severity") == "fail":
            failures.append(defect.get("defect_code"))

    result = {
        "schema_version": "1",
        "status": "fail" if failures else "pass",
        "failures": sorted(set(failures)),
    }

    output_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    output_path = Path("outputs/s4/gate_result.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    result = evaluate_hard_gates(
        blocks_path=Path("outputs/s2/blocks.json"),
        manifest_path=Path("outputs/s2/manifest.json"),
        integrity_path=Path("outputs/s3/integrity_report.json"),
        output_path=output_path,
    )
    print(f"Gate result: {result}")
