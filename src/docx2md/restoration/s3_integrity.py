import json
from pathlib import Path
from datetime import datetime, timezone


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def generate_integrity_and_review(
    restored_path: Path,
    blocks_path: Path,
    manifest_path: Path,
    integrity_path: Path,
    review_list_path: Path,
) -> None:
    blocks = _load_json(blocks_path)
    manifest = _load_json(manifest_path)
    restored_text = restored_path.read_text(encoding="utf-8")

    block_results = []
    defects = []
    review_entries = []

    for row in manifest["rows"]:
        block_id = row["block_id"]
        payload_ref = row.get("payload_ref")
        strategy = row.get("resolved_restore_strategy")

        status = "restored"
        defect_code = None

        if payload_ref and not Path(payload_ref).exists():
            status = "failed"
            defect_code = "PAYLOAD_MISSING"
            defects.append(
                {
                    "defect_code": defect_code,
                    "block_id": block_id,
                    "severity": "fail",
                    "evidence": payload_ref,
                }
            )

        if strategy in ("review_only", "exported_image"):
            status = "review"
            review_entries.append(
                {
                    "block_id": block_id,
                    "review_type": "table_too_complex",
                    "original_owner_bundle": "",
                    "original_field_label": "",
                    "original_ownership_role": "",
                    "context_summary": "",
                    "suggested_action": "escalate_to_human",
                    "agent_remediable": "no",
                }
            )

        block_results.append(
            {
                "block_id": block_id,
                "status": status,
                "defect_code": defect_code,
                "restore_evidence": strategy,
            }
        )

    if "@@BLOCK_START" in restored_text or "@@BLOCK_END" in restored_text:
        defects.append(
            {
                "defect_code": "PLACEHOLDER_ORPHAN",
                "bundle_id": None,
                "severity": "fail",
                "evidence": "Unresolved placeholder tokens remain in restored output",
            }
        )

    integrity = {
        "schema_version": "1",
        "source_fingerprint": blocks["source_fingerprint"],
        "run_id": manifest["run_id"],
        "run_timestamp": datetime.now(timezone.utc).isoformat(),
        "blocks_count": len(blocks["blocks"]),
        "extracted_count": len(manifest["rows"]),
        "restored_count": len([b for b in block_results if b["status"] == "restored"]),
        "failed_count": len([b for b in block_results if b["status"] == "failed"]),
        "review_needed_count": len(review_entries),
        "defects": defects,
        "block_results": block_results,
    }

    review_list = {
        "schema_version": "1",
        "source_fingerprint": blocks["source_fingerprint"],
        "run_id": manifest["run_id"],
        "review_entries": review_entries,
    }

    integrity_path.write_text(
        json.dumps(integrity, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    review_list_path.write_text(
        json.dumps(review_list, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    generate_integrity_and_review(
        restored_path=Path("outputs/s3/restored.md"),
        blocks_path=Path("outputs/s2/blocks.json"),
        manifest_path=Path("outputs/s2/manifest.json"),
        integrity_path=Path("outputs/s3/integrity_report.json"),
        review_list_path=Path("outputs/s3/review_list.json"),
    )
    print("Integrity report written: outputs/s3/integrity_report.json")
