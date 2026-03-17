import json
from pathlib import Path


def verify_s3(output_dir: Path) -> dict[str, object]:
    checks: dict[str, object] = {}

    restored_text = (output_dir / "restored.md").read_text(encoding="utf-8")
    survival = json.loads(
        (output_dir / "placeholder_survival.json").read_text(encoding="utf-8")
    )
    integrity = json.loads(
        (output_dir / "integrity_report.json").read_text(encoding="utf-8")
    )

    checks["placeholders_resolved"] = (
        "@@BLOCK_START" not in restored_text and "@@BLOCK_END" not in restored_text
    )
    checks["placeholder_survival_ok"] = survival.get("survival_ok", False)
    checks["integrity_defect_count"] = len(integrity.get("defects", []))
    checks["integrity_report_exists"] = True

    checks["gate_pass"] = all(
        [
            checks["placeholders_resolved"],
            checks["placeholder_survival_ok"],
        ]
    )

    return checks


if __name__ == "__main__":
    results = verify_s3(Path("outputs/s3"))
    print("S3 Verification Results:")
    for k, v in results.items():
        print(f"  {k}: {v}")
