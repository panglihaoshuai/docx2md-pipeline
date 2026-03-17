import json
from pathlib import Path

from docx2md.inventory.verify_s1 import verify_s1
from docx2md.extraction.verify_s2 import verify_s2
from docx2md.restoration.verify_s3 import verify_s3


def verify_final(doc_path: Path) -> dict:
    s1 = verify_s1(doc_path)
    s2 = verify_s2(Path("outputs/s2"))
    s3 = verify_s3(Path("outputs/s3"))

    gate = json.loads(Path("outputs/s4/gate_result.json").read_text(encoding="utf-8"))
    routing = json.loads(
        Path("outputs/s4/routing_decision.json").read_text(encoding="utf-8")
    )

    final = {
        "s1_gate": s1["gate_pass"],
        "s2_gate": s2["gate_pass"],
        "s3_gate": s3["gate_pass"],
        "hard_gate": gate.get("status") == "pass",
        "routing": routing.get("route"),
    }
    final["p0_pass"] = all(
        [
            final["s1_gate"],
            final["s2_gate"],
            final["s3_gate"],
            final["hard_gate"],
            final["routing"] == "promote",
        ]
    )

    Path("outputs/final/final_verification.json").write_text(
        json.dumps(final, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return final


if __name__ == "__main__":
    doc_path = Path("D:/（数学—四上—冀教版）倍数与因数.docx")
    result = verify_final(doc_path)
    print(f"Final verification: {result}")
