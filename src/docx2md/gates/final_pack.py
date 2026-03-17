import json
import shutil
from pathlib import Path


def _copy(src: Path, dest_dir: Path) -> None:
    if src.exists():
        shutil.copy2(src, dest_dir / src.name)


def build_final_pack(base_output_dir: Path) -> dict[str, object]:
    base_output_dir.mkdir(parents=True, exist_ok=True)
    final_dir = base_output_dir / "final"
    final_dir.mkdir(parents=True, exist_ok=True)

    s2_dir = base_output_dir / "s2"
    s3_dir = base_output_dir / "s3"
    s4_dir = base_output_dir / "s4"

    artifacts = [
        s2_dir / "blocks.json",
        s2_dir / "manifest.json",
        s2_dir / "rewrite_audit.json",
        s3_dir / "converted.md",
        s3_dir / "restored.md",
        s3_dir / "integrity_report.json",
        s3_dir / "review_list.json",
        s3_dir / "placeholder_survival.json",
        s3_dir / "placeholder_status.json",
        s4_dir / "gate_result.json",
        s4_dir / "score_bundle.json",
        s4_dir / "routing_decision.json",
    ]

    missing = [str(p) for p in artifacts if not p.exists()]
    if missing:
        raise RuntimeError("Final pack missing artifacts:\n" + "\n".join(missing))

    for artifact in artifacts:
        _copy(artifact, final_dir)

    routing = json.loads((s4_dir / "routing_decision.json").read_text(encoding="utf-8"))
    promotion: dict[str, object] = {
        "schema_version": "1",
        "status": "pass" if routing.get("route") == "promote" else "hold",
        "route": routing.get("route"),
    }

    promotion_path = final_dir / "promotion_result.json"
    promotion_path.write_text(
        json.dumps(promotion, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return promotion


if __name__ == "__main__":
    result = build_final_pack(Path("outputs"))
    print(f"Final pack built. Promotion: {result}")
