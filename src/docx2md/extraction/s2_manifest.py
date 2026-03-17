import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone


def _fingerprint_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def build_manifest(
    blocks_path: Path,
    allocations_path: Path,
    converter_input_ref: Path,
    output_path: Path,
) -> dict:
    blocks = json.loads(blocks_path.read_text(encoding="utf-8"))
    allocations = json.loads(allocations_path.read_text(encoding="utf-8"))

    source_fingerprint = blocks["source_fingerprint"]
    blocks_fingerprint = _fingerprint_file(blocks_path)
    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S")

    rows = []
    for alloc in allocations:
        rows.append(
            {
                "block_id": alloc["block_id"],
                "start_token": alloc["start_token"],
                "end_token": alloc["end_token"],
                "payload_ref": alloc["payload_ref"],
                "resolved_restore_strategy": alloc["restore_strategy"],
                "status": "inserted",
            }
        )

    manifest = {
        "schema_version": "1",
        "source_fingerprint": source_fingerprint,
        "blocks_fingerprint": blocks_fingerprint,
        "run_id": run_id,
        "converter_profile": "markitdown",
        "converter_input_ref": str(converter_input_ref),
        "rows": rows,
    }

    output_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def write_rewrite_audit_snapshot(
    blocks_path: Path,
    allocations_path: Path,
    stub_path: Path,
    output_path: Path,
) -> None:
    blocks = json.loads(blocks_path.read_text(encoding="utf-8"))
    allocations = json.loads(allocations_path.read_text(encoding="utf-8"))

    snapshot = {
        "schema_version": "1",
        "source_fingerprint": blocks["source_fingerprint"],
        "blocks_count": len(blocks["blocks"]),
        "allocations_count": len(allocations),
        "placeholder_pair_count": len(allocations),
        "stub_path": str(stub_path),
    }

    output_path.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    output_dir = Path("outputs/s2")
    blocks_path = output_dir / "blocks.json"
    allocations_path = output_dir / "block_allocations.json"
    converter_input_ref = output_dir / "converter_source.docx"

    manifest_path = output_dir / "manifest.json"
    audit_path = output_dir / "rewrite_audit.json"
    stub_path = output_dir / "content.stub.md"

    build_manifest(blocks_path, allocations_path, converter_input_ref, manifest_path)
    write_rewrite_audit_snapshot(blocks_path, allocations_path, stub_path, audit_path)
    print(f"Manifest: {manifest_path}")
    print(f"Audit snapshot: {audit_path}")
