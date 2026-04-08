import json
import re
from pathlib import Path
from typing import cast


def _load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _normalize_placeholders(md_text: str) -> str:
    return md_text.replace("@@BLOCK\\_START", "@@BLOCK_START").replace(
        "@@BLOCK\\_END", "@@BLOCK_END"
    )


def _unescape_fill_blanks(md_text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        return match.group(0).replace("\\_", "_")

    return re.sub(r"(?:\\_){2,}", _replace, md_text)


def _normalize_payload_ref(payload_ref: str | None, base_dir: Path) -> str | None:
    if not payload_ref:
        return None
    path = Path(payload_ref)
    if path.is_absolute():
        try:
            rel = path.relative_to(base_dir)
        except ValueError:
            return path.as_posix()
        rel_from_md = Path("..") / rel
        return rel_from_md.as_posix()
    return payload_ref.replace("\\", "/")


def _render_table(strategy: str, summary: str, payload_ref: str | None) -> str:
    if strategy == "markdown_table":
        if payload_ref:
            table_path = Path(payload_ref)
            if table_path.exists():
                return table_path.read_text(encoding="utf-8")
        return f"| {summary} |\n| --- |"
    if strategy == "html_table":
        return f"<table><tr><td>{summary}</td></tr></table>"
    if strategy == "exported_image":
        if payload_ref:
            return f"![]({payload_ref})"
        return "<!--TABLE_EXPORT_MISSING-->"
    return "<!--TABLE_REVIEW_ONLY-->"


def _render_formula(strategy: str, payload_ref: str | None, summary: str) -> str:
    formula_text = summary
    if payload_ref:
        payload_path = Path(payload_ref)
        if payload_path.exists():
            formula_text = payload_path.read_text(encoding="utf-8").strip()
    if strategy == "latex_inline":
        return f"${formula_text}$"
    return f"$$\n{formula_text}\n$$"


def restore_markdown(
    converted_path: Path,
    blocks_path: Path,
    manifest_path: Path,
    output_path: Path,
    diagnostics_path: Path,
) -> None:
    md_text = converted_path.read_text(encoding="utf-8")
    md_text = _normalize_placeholders(md_text)
    blocks = _load_json(blocks_path)
    manifest = _load_json(manifest_path)

    base_dir = converted_path.parent.parent
    blocks_list = cast(list[dict[str, object]], blocks.get("blocks", []))
    rows = cast(list[dict[str, object]], manifest.get("rows", []))
    block_map = {
        cast(str, b["block_id"]): b for b in blocks_list if isinstance(b, dict)
    }
    replacements = 0

    for row in rows:
        block_id = cast(str, row["block_id"])
        start_token = cast(str, row["start_token"])
        end_token = cast(str, row["end_token"])
        payload_ref = cast(str | None, row.get("payload_ref"))
        strategy = cast(str, row.get("resolved_restore_strategy"))

        block = block_map.get(block_id, {})
        summary = cast(str, block.get("structural_summary", ""))

        if block.get("block_type") == "image":
            normalized_ref = _normalize_payload_ref(payload_ref, base_dir)
            replacement = (
                f"![]({normalized_ref})" if normalized_ref else "<!--IMAGE_MISSING-->"
            )
        elif block.get("block_type") == "table":
            table_ref = (
                payload_ref
                if strategy == "markdown_table"
                else _normalize_payload_ref(payload_ref, base_dir)
            )
            replacement = _render_table(strategy, summary, table_ref)
        elif block.get("field_label") == "formula" and strategy in (
            "latex_inline",
            "latex_block",
        ):
            replacement = _render_formula(strategy, payload_ref, summary)
        else:
            replacement = "<!--BLOCK_REVIEW_ONLY-->"

        if start_token in md_text and end_token in md_text:
            before, rest = md_text.split(start_token, 1)
            _, after = rest.split(end_token, 1)
            md_text = before + replacement + after
            replacements += 1

    md_text = _unescape_fill_blanks(md_text)
    output_path.write_text(md_text, encoding="utf-8")

    diagnostics = {
        "replacements": replacements,
        "unresolved_tokens": bool(
            re.search(r"@@BLOCK\\?_START|@@BLOCK\\?_END", md_text)
        ),
    }
    diagnostics_path.write_text(
        json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    restore_markdown(
        converted_path=Path("outputs/s3/converted.md"),
        blocks_path=Path("outputs/s2/blocks.json"),
        manifest_path=Path("outputs/s2/manifest.json"),
        output_path=Path("outputs/s3/restored.md"),
        diagnostics_path=Path("outputs/s3/restore_diagnostics.json"),
    )
    print("Restored markdown written: outputs/s3/restored.md")
