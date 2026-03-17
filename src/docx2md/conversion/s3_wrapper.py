import json
from pathlib import Path

from docx2md.conversion.markitdown_wrapper import convert_docx_to_md
from docx2md.conversion.placeholder_scan import write_placeholder_status


def run_s3_1() -> dict:
    input_docx = Path("outputs/s2/converter_source.docx")
    output_md = Path("outputs/s3/converted.md")
    output_md.parent.mkdir(parents=True, exist_ok=True)

    # Convert twice to verify placeholder stability
    convert_docx_to_md(input_docx, output_md)
    first_status = write_placeholder_status(
        output_md, Path("outputs/s3/placeholder_status.json")
    )

    convert_docx_to_md(input_docx, output_md)
    second_status = write_placeholder_status(
        output_md, Path("outputs/s3/placeholder_status_2.json")
    )

    survival = {
        "token_count_match": first_status["token_count"]
        == second_status["token_count"],
        "orphans_match": first_status["orphans"] == second_status["orphans"],
        "duplicates_match": first_status["duplicates"] == second_status["duplicates"],
        "survival_ok": first_status == second_status,
    }

    Path("outputs/s3/placeholder_survival.json").write_text(
        json.dumps(survival, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return survival


if __name__ == "__main__":
    result = run_s3_1()
    print(f"S3-1 survival: {result}")
