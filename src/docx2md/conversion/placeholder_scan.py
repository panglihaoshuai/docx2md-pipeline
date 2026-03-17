import json
import re
from pathlib import Path


TOKEN_PATTERN = re.compile(
    r"@@BLOCK\\?_(START|END):(?P<kind>IMAGE|TABLE):id=(?P<id>[0-9a-f]{16}):v1@@"
)


def scan_placeholders(md_text: str) -> dict[str, object]:
    matches = TOKEN_PATTERN.finditer(md_text)
    found = [m.group(0) for m in matches]
    ids = [m.group("id") for m in TOKEN_PATTERN.finditer(md_text)]

    start_ids = [
        m.group("id") for m in TOKEN_PATTERN.finditer(md_text) if "START" in m.group(0)
    ]
    end_ids = [
        m.group("id") for m in TOKEN_PATTERN.finditer(md_text) if "END" in m.group(0)
    ]

    orphans = list(set(start_ids).symmetric_difference(set(end_ids)))
    duplicates = [i for i in ids if ids.count(i) > 2]

    return {
        "token_count": len(found),
        "unique_ids": len(set(ids)),
        "orphans": sorted(orphans),
        "duplicates": sorted(set(duplicates)),
        "tokens": found,
    }


def write_placeholder_status(md_path: Path, output_path: Path) -> dict[str, object]:
    md_text = md_path.read_text(encoding="utf-8")
    status = scan_placeholders(md_text)
    output_path.write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return status


if __name__ == "__main__":
    md_path = Path("outputs/s3/converted.md")
    output_path = Path("outputs/s3/placeholder_status.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    status = write_placeholder_status(md_path, output_path)
    print(f"Placeholder status: {status}")
