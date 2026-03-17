import json
from pathlib import Path


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def score_and_route(
    gate_result_path: Path,
    integrity_path: Path,
    review_list_path: Path,
    output_score_path: Path,
    output_route_path: Path,
) -> dict:
    gate = _load_json(gate_result_path)
    integrity = _load_json(integrity_path)
    review = _load_json(review_list_path)

    if gate.get("status") == "fail":
        route = "reject"
        score = 0
    else:
        hold_count = len(review.get("review_entries", []))
        score = max(100 - hold_count * 5, 0)
        route = "hold" if hold_count > 0 else "promote"

    score_bundle = {
        "schema_version": "1",
        "score": score,
        "defect_count": len(integrity.get("defects", [])),
        "review_count": len(review.get("review_entries", [])),
    }

    routing_decision = {
        "schema_version": "1",
        "route": route,
        "reason": "hard_gate_failed"
        if gate.get("status") == "fail"
        else "review_hold"
        if route == "hold"
        else "clean",
    }

    output_score_path.write_text(
        json.dumps(score_bundle, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    output_route_path.write_text(
        json.dumps(routing_decision, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return routing_decision


if __name__ == "__main__":
    output_dir = Path("outputs/s4")
    output_dir.mkdir(parents=True, exist_ok=True)
    score_and_route(
        gate_result_path=output_dir / "gate_result.json",
        integrity_path=Path("outputs/s3/integrity_report.json"),
        review_list_path=Path("outputs/s3/review_list.json"),
        output_score_path=output_dir / "score_bundle.json",
        output_route_path=output_dir / "routing_decision.json",
    )
    print("Score and routing decision written")
