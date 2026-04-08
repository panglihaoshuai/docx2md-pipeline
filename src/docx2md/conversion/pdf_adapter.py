import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path


class PDFAdapterError(RuntimeError):
    pass


def _source_fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _is_local_image_ref(ref: str) -> bool:
    suffix = Path(ref).suffix.lower()
    return suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}


def _token_for(block_id: str, kind: str, edge: str) -> str:
    return f"@@BLOCK_{edge}:{kind}:id={block_id}:v1@@"


def _block_id(source_fingerprint: str, kind: str, order_hint: int, seed: str) -> str:
    return hashlib.sha256(
        f"{source_fingerprint}:{kind}:{order_hint}:{seed}".encode("utf-8")
    ).hexdigest()[:16]


def _image_block(
    block_id: str, image_name: str, payload_ref: Path, order_hint: int
) -> dict[str, object]:
    return {
        "block_id": block_id,
        "block_type": "image",
        "bundle_id": f"pdf_image_{block_id}",
        "field_label": image_name,
        "ownership_role": "pdf_adapter",
        "source_paragraph_index": 0,
        "source_order_hint": order_hint,
        "pre_context": image_name,
        "post_context": image_name,
        "structural_summary": image_name,
        "content_hash": hashlib.sha256(payload_ref.read_bytes()).hexdigest()[:16],
        "restore_strategy": "exported_image",
    }


def _table_block(block_id: str, summary: str, order_hint: int) -> dict[str, object]:
    return {
        "block_id": block_id,
        "block_type": "table",
        "bundle_id": f"pdf_table_{block_id}",
        "field_label": "table",
        "ownership_role": "pdf_adapter",
        "source_paragraph_index": 0,
        "source_order_hint": order_hint,
        "pre_context": summary[:50],
        "post_context": summary[:50],
        "structural_summary": summary,
        "content_hash": hashlib.sha256(summary.encode("utf-8")).hexdigest()[:16],
        "restore_strategy": "markdown_table",
    }


def _formula_block(
    block_id: str, formula_text: str, order_hint: int, strategy: str
) -> dict[str, object]:
    summary = formula_text.strip().replace("\n", " ")[:120]
    return {
        "block_id": block_id,
        "block_type": "other_risky",
        "bundle_id": f"pdf_formula_{block_id}",
        "field_label": "formula",
        "ownership_role": "pdf_adapter",
        "source_paragraph_index": 0,
        "source_order_hint": order_hint,
        "pre_context": summary[:50],
        "post_context": summary[:50],
        "structural_summary": summary,
        "content_hash": hashlib.sha256(formula_text.encode("utf-8")).hexdigest()[:16],
        "restore_strategy": strategy,
    }


def _manifest_row(
    block_id: str, payload_ref: Path | None, kind: str, strategy: str
) -> dict[str, object]:
    return {
        "block_id": block_id,
        "start_token": _token_for(block_id, kind, "START"),
        "end_token": _token_for(block_id, kind, "END"),
        "payload_ref": str(payload_ref) if payload_ref else None,
        "resolved_restore_strategy": strategy,
        "status": "inserted",
    }


def _table_summary(table_markdown: str) -> str:
    lines = [line.strip() for line in table_markdown.splitlines() if line.strip()]
    if not lines:
        return "table"
    return lines[0][:120]


def _text_from_kids(node: object) -> str:
    parts: list[str] = []

    def _visit(item: object) -> None:
        if isinstance(item, dict):
            content = item.get("content")
            if isinstance(content, str) and content.strip():
                parts.append(content.strip())
            kids = item.get("kids")
            if isinstance(kids, list):
                for kid in kids:
                    _visit(kid)
        elif isinstance(item, list):
            for child in item:
                _visit(child)

    _visit(node)
    return " ".join(parts).strip()


def _table_markdown_from_json_rows(rows: list[object]) -> str | None:
    normalized_rows: list[list[str]] = []
    max_cols = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        cells = row.get("cells")
        if not isinstance(cells, list):
            continue
        rendered_cells: list[tuple[int, str]] = []
        for cell in cells:
            if not isinstance(cell, dict):
                continue
            col_num = cell.get("column number", 0)
            if not isinstance(col_num, int):
                col_num = 0
            rendered_cells.append((col_num, _text_from_kids(cell.get("kids", []))))
        if not rendered_cells:
            continue
        rendered_cells.sort(key=lambda x: x[0])
        row_values = [text for _, text in rendered_cells]
        max_cols = max(max_cols, len(row_values))
        normalized_rows.append(row_values)

    if not normalized_rows:
        return None

    for row_values in normalized_rows:
        while len(row_values) < max_cols:
            row_values.append("")

    header = normalized_rows[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * max_cols) + " |",
    ]
    for row_values in normalized_rows[1:]:
        lines.append("| " + " | ".join(row_values) + " |")
    return "\n".join(lines) + "\n"


def _extract_table_blocks_from_json(
    data: object,
    source_fingerprint: str,
    base_order: int,
    tables_dir: Path,
) -> tuple[list[dict[str, object]], list[dict[str, object]], list[str], int]:
    blocks: list[dict[str, object]] = []
    rows: list[dict[str, object]] = []
    placeholders: list[str] = []
    order_hint = base_order
    seen_tables: set[str] = set()

    def _visit(node: object) -> None:
        nonlocal order_hint
        if isinstance(node, dict):
            node_type = node.get("type")
            table_rows = node.get("rows")
            if node_type == "table" and isinstance(table_rows, list):
                table_md = _table_markdown_from_json_rows(table_rows)
                if table_md and table_md not in seen_tables:
                    seen_tables.add(table_md)
                    block_id = _block_id(
                        source_fingerprint, "table", order_hint, table_md
                    )
                    summary = _table_summary(table_md)
                    table_path = tables_dir / f"{block_id}.md"
                    table_path.write_text(table_md, encoding="utf-8")
                    blocks.append(_table_block(block_id, summary, order_hint))
                    rows.append(
                        _manifest_row(block_id, table_path, "TABLE", "markdown_table")
                    )
                    placeholders.append(
                        f"{_token_for(block_id, 'TABLE', 'START')}\n{_token_for(block_id, 'TABLE', 'END')}"
                    )
                    order_hint += 1
            for value in node.values():
                _visit(value)
        elif isinstance(node, list):
            for item in node:
                _visit(item)

    _visit(data)
    return blocks, rows, placeholders, order_hint


def _extract_formula_blocks_from_json(
    data: object,
    source_fingerprint: str,
    base_order: int,
) -> list[str]:
    formulas: list[str] = []
    seen: set[str] = set()

    def _visit(node: object) -> None:
        if isinstance(node, dict):
            node_type = node.get("type")
            content = node.get("content")
            if node_type == "formula" and isinstance(content, str) and content.strip():
                formula_text = content.strip()
                if formula_text not in seen:
                    seen.add(formula_text)
                    formulas.append(formula_text)
            for value in node.values():
                _visit(value)
        elif isinstance(node, list):
            for item in node:
                _visit(item)

    _visit(data)
    return formulas


def _rewrite_markdown_tables(
    md_text: str,
    source_fingerprint: str,
    base_order: int,
    tables_dir: Path,
) -> tuple[str, list[dict[str, object]], list[dict[str, object]], int]:
    pattern = re.compile(
        r"(^\|.+\|\s*\n^\|\s*[-:| ]+\|\s*(?:\n^\|.*\|\s*)+)",
        re.MULTILINE,
    )
    blocks: list[dict[str, object]] = []
    rows: list[dict[str, object]] = []
    order_hint = base_order

    def _replace(match: re.Match[str]) -> str:
        nonlocal order_hint
        table_md = match.group(1)
        block_id = _block_id(source_fingerprint, "table", order_hint, table_md)
        summary = _table_summary(table_md)
        table_path = tables_dir / f"{block_id}.md"
        table_path.write_text(table_md.strip() + "\n", encoding="utf-8")
        blocks.append(_table_block(block_id, summary, order_hint))
        rows.append(_manifest_row(block_id, table_path, "TABLE", "markdown_table"))
        order_hint += 1
        return f"{_token_for(block_id, 'TABLE', 'START')}\n{_token_for(block_id, 'TABLE', 'END')}"

    return pattern.sub(_replace, md_text), blocks, rows, order_hint


def _extract_formula_blocks(
    md_text: str,
    source_fingerprint: str,
    base_order: int,
) -> list[str]:
    formulas: list[str] = []
    seen: set[str] = set()
    # Step 1 — normalize \$ (Marker artifact) → $
    t = md_text.replace("\\$", "$")

    # Step 2 — extract inline formulas FIRST and remove them.
    # Placeholders prevent block-pattern from seeing inline $ delimiters.
    _inline_placeholder = "__IL_FML__"
    t_for_block = t
    inline_formulas: list[str] = [
        m.group(0) for m in re.finditer(r"(?<!\$)\$([^$\n]+)\$(?!\$)", t)
    ]
    for f in inline_formulas:
        t_for_block = t_for_block.replace(f, _inline_placeholder, 1)

    # Step 3 — extract block formulas from cleaned text.
    # Build cleaned text by walking through matches in a single left-to-right pass,
    # so position shifts from in-string replacements never cause misalignment.
    cleaned_parts: list[str] = []
    last_end = 0
    for m in re.finditer(r"\$\$(.+?)\$\$", t_for_block, re.DOTALL):
        content = m.group(1).strip()
        if content.startswith(("^", "_")):
            # Corrupted inline (Marker consumed the opening $).
            # Keep everything before it, replace the corrupted span with a newline.
            cleaned_parts.append(t_for_block[last_end : m.start()])
            cleaned_parts.append("\n")
            last_end = m.end()
            continue
        formula_text = m.group(0)
        if formula_text not in seen:
            seen.add(formula_text)
            formulas.append(formula_text)
        # Valid formula: keep everything before it, then nothing
        # (the placeholder will be inserted by the caller in the returned text)
        cleaned_parts.append(t_for_block[last_end : m.start()])
        last_end = m.end()
    cleaned_parts.append(t_for_block[last_end:])
    t_for_block = "".join(cleaned_parts)

    return formulas


def _fix_mathtext_corruption(md_text: str) -> str:
    """
    Marker mathtext rendering corrupts some inline formulas in specific ways.
    Repair known patterns so the final markdown contains correct LaTeX.

    Known corruption patterns
    -------------------------
    1. $x^2 ...$  → Marker consumes the opening $ and the first char X,
       rendering the inline as $$^X content$$.  The block pattern then
       incorrectly extracts |^X content$$|.  We recover the leading char.

    2. $\\frac{a}{b}$ → Marker consumes the opening $ and the \\, rendering
       rac{a}{b}.  Restore the leading backslash.

    3. $e=mc^2$  → Marker splits across lines: "= mc^2\\$\\n\\$".
       The orphaned \\$ at end-of-line is the remains of the corrupted $.

    4. Lines that end with \\$ and are otherwise empty/prefixed with whitespace
       are orphaned closing dollars from corrupted inline formulas.
    """
    t = md_text

    # Pattern 1 & 2 — find ALL $$...$$ spans with a LEFT-TO-RIGHT pass.
    # Key challenge: when an inline like $providers^2$ is corrupted to
    # $$providers^2...$$16...$$40, the first $$ (eaten opening) and the $$
    # that was INSIDE the content (eaten closing) are BOTH at positions
    # less than the next VALID $$.  We must skip them.
    #
    # Algorithm: find all $$ positions first, then pair them up.
    # A valid $$...$$ span starts with an opening $$ whose CLOSING $$
    # is the NEXT unmatched $$ in the sequence.
    dollar_positions: list[int] = []
    search_pos = 0
    while True:
        idx = t.find("$$", search_pos)
        if idx == -1:
            break
        dollar_positions.append(idx)
        search_pos = idx + 2

    if not dollar_positions:
        return t

    # Pair up opening (even indices) with closing (odd indices)
    all_spans: list[tuple[int, int, str]] = []
    skip_these: set[int] = set()
    i = 0
    while i < len(dollar_positions):
        opening_idx = dollar_positions[i]
        # Find the next $$ that hasn't been paired yet
        if i + 1 < len(dollar_positions):
            closing_idx = dollar_positions[i + 1]
            content = t[opening_idx + 2 : closing_idx]
            all_spans.append((opening_idx, closing_idx, content))
            i += 2
        else:
            # Orphaned opening $$ with no closing pair
            i += 1

    if not all_spans:
        return t

    # Rebuild the string, processing each valid span
    result_parts: list[str] = []
    last_pos = 0
    for start, end, content in all_spans:
        result_parts.append(t[last_pos:start])

        stripped = content.strip()
        if stripped.startswith("rac"):
            # \frac corruption: rac{ → \frac{
            result_parts.append(r"$\frac{" + stripped[3:])
        elif stripped.startswith("int{"):
            # \int corruption: int{ → \int{
            result_parts.append(r"$\int{" + stripped[4:])
        elif stripped.startswith(("^", "_")):
            # Leading char eaten by Marker — cannot recover
            result_parts.append("<!-- FORMULA_REVIEW: inline mathtext corruption -->\n")
        else:
            # Valid block formula or unrecognised content — keep as-is
            result_parts.append(t[start:end])

        last_pos = end + 2

    result_parts.append(t[last_pos:])
    t = "".join(result_parts)

    # Pattern 3 — orphaned \$ at end of line followed by an empty/blank line.
    # These come from block-level inline formulas where Marker ate the first
    # char and split the inline across two lines.  The orphaned \$ at end of
    # line cannot be paired.  Mark for review.
    lines = t.split("\n")
    fixed_lines: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.rstrip()
        if stripped.endswith("\\$") and i + 1 < len(lines):
            next_line = lines[i + 1].strip()
            if next_line == "\\$":
                # Orphaned pair — mark for review
                fixed_lines.append(
                    "<!-- FORMULA_REVIEW: inline mathtext (orphaned $) -->\n"
                )
                i += 2
                continue
        # A bare \$ line is a leftover closing delimiter — delete it
        if stripped == "\\$":
            i += 1
            continue
        fixed_lines.append(line)
        i += 1
    t = "\n".join(fixed_lines)

    return t


def _write_formula_payload(
    formulas_dir: Path, block_id: str, formula_text: str
) -> Path:
    payload_path = formulas_dir / f"{block_id}.tex"
    # Strip leading/trailing $$ block delimiters if present so the .tex file
    # contains clean LaTeX (not markdown $$ wrappers).
    tex_content = formula_text.strip()
    if tex_content.startswith("$$"):
        tex_content = tex_content[2:]
    if tex_content.endswith("$$"):
        tex_content = tex_content[:-2]
    payload_path.write_text(tex_content.strip(), encoding="utf-8")
    return payload_path


def _rewrite_formula_placeholders(
    md_text: str,
    formula_texts: list[str],
    source_fingerprint: str,
    base_order: int,
    formulas_dir: Path,
) -> tuple[str, list[dict[str, object]], list[dict[str, object]], int]:
    blocks: list[dict[str, object]] = []
    rows: list[dict[str, object]] = []
    order_hint = base_order
    updated_md = md_text

    for formula_text in formula_texts:
        escaped = re.escape(formula_text)
        line_pattern = re.compile(rf"(?m)^[ \t]*{escaped}[ \t]*$")
        inline_pattern = re.compile(escaped)

        strategy = "latex_block"
        replacement = None
        if line_pattern.search(updated_md):
            replacement = line_pattern
            strategy = "latex_block"
        elif inline_pattern.search(updated_md):
            replacement = inline_pattern
            strategy = "latex_inline"

        block_id = _block_id(source_fingerprint, "formula", order_hint, formula_text)
        payload_path = _write_formula_payload(formulas_dir, block_id, formula_text)
        blocks.append(_formula_block(block_id, formula_text, order_hint, strategy))
        rows.append(_manifest_row(block_id, payload_path, "FORMULA", strategy))
        placeholder = f"{_token_for(block_id, 'FORMULA', 'START')}{_token_for(block_id, 'FORMULA', 'END')}"
        if strategy == "latex_block":
            placeholder = f"{_token_for(block_id, 'FORMULA', 'START')}\n{_token_for(block_id, 'FORMULA', 'END')}"

        if replacement is line_pattern:
            updated_md = line_pattern.sub(placeholder, updated_md, count=1)
        elif replacement is inline_pattern:
            updated_md = inline_pattern.sub(placeholder, updated_md, count=1)
        else:
            updated_md = updated_md.rstrip() + "\n\n" + placeholder + "\n"
        order_hint += 1

    return updated_md, blocks, rows, order_hint


def _rewrite_markdown_assets(
    md_text: str,
    raw_output_dir: Path,
    images_dir: Path,
    source_fingerprint: str,
    base_order: int,
) -> tuple[str, list[dict[str, object]], list[dict[str, object]]]:
    pattern = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
    blocks: list[dict[str, object]] = []
    rows: list[dict[str, object]] = []
    image_index = base_order

    def _replace(match: re.Match[str]) -> str:
        nonlocal image_index
        raw_ref = match.group(1).strip()
        clean_ref = raw_ref.strip("\"'")

        if not _is_local_image_ref(clean_ref):
            return match.group(0)

        source_path = (raw_output_dir / clean_ref).resolve()
        try:
            source_path.relative_to(raw_output_dir.resolve())
        except ValueError:
            raise PDFAdapterError(f"Unsafe asset path in markdown: {clean_ref}")

        if not source_path.exists() or not source_path.is_file():
            # Marker places images in an "images/" subfolder of raw_output_dir
            alt_path = (raw_output_dir / "images" / clean_ref.lstrip("/")).resolve()
            if alt_path.exists() and alt_path.is_file():
                source_path = alt_path
            else:
                raise PDFAdapterError(f"Referenced image not found: {source_path}")

        target_path = images_dir / source_path.name
        target_path.write_bytes(source_path.read_bytes())
        block_id = _block_id(source_fingerprint, "image", image_index, source_path.name)
        image_index += 1
        blocks.append(
            _image_block(block_id, source_path.name, target_path, image_index)
        )
        rows.append(_manifest_row(block_id, target_path, "IMAGE", "exported_image"))
        return f"{_token_for(block_id, 'IMAGE', 'START')}\n{_token_for(block_id, 'IMAGE', 'END')}"

    return pattern.sub(_replace, md_text), blocks, rows


def adapt_pdf_outputs(
    pdf_path: Path,
    markdown_path: Path,
    json_path: Path | None,
    raw_output_dir: Path,
    s2_dir: Path,
    s3_dir: Path,
) -> dict[str, object]:
    if not pdf_path.exists():
        raise PDFAdapterError(f"PDF not found: {pdf_path}")
    if not markdown_path.exists():
        raise PDFAdapterError(f"Marker markdown output missing: {markdown_path}")
    json_data: dict[str, object] | None = None
    if json_path is not None and json_path.exists():
        json_data = json.loads(json_path.read_text(encoding="utf-8"))

    s2_dir.mkdir(parents=True, exist_ok=True)
    s3_dir.mkdir(parents=True, exist_ok=True)
    images_dir = s2_dir / "assets" / "images"
    tables_dir = s2_dir / "assets" / "tables"
    formulas_dir = s2_dir / "assets" / "formulas"
    images_dir.mkdir(parents=True, exist_ok=True)
    tables_dir.mkdir(parents=True, exist_ok=True)
    formulas_dir.mkdir(parents=True, exist_ok=True)

    source_fingerprint = _source_fingerprint(pdf_path)
    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%d_%H%M%S")

    original_md = markdown_path.read_text(encoding="utf-8")
    converted_md, image_blocks, image_rows = _rewrite_markdown_assets(
        original_md,
        raw_output_dir,
        images_dir,
        source_fingerprint,
        0,
    )
    converted_md, table_blocks, table_rows, next_order = _rewrite_markdown_tables(
        converted_md,
        source_fingerprint,
        len(image_blocks),
        tables_dir,
    )
    json_table_blocks: list[dict[str, object]] = []
    json_table_rows: list[dict[str, object]] = []
    if json_data is not None and not table_blocks:
        (
            json_table_blocks,
            json_table_rows,
            json_table_placeholders,
            next_order,
        ) = _extract_table_blocks_from_json(
            json_data,
            source_fingerprint,
            next_order,
            tables_dir,
        )
        if json_table_placeholders:
            converted_md = (
                converted_md.rstrip()
                + "\n\n"
                + "\n\n".join(json_table_placeholders)
                + "\n"
            )
    formula_texts: list[str] = []
    if json_data is not None:
        formula_texts = _extract_formula_blocks_from_json(
            json_data, source_fingerprint, next_order
        )
    if not formula_texts:
        formula_texts = _extract_formula_blocks(
            converted_md, source_fingerprint, next_order
        )
    converted_md, formula_blocks, formula_rows, next_order = (
        _rewrite_formula_placeholders(
            converted_md,
            formula_texts,
            source_fingerprint,
            next_order,
            formulas_dir,
        )
    )
    # Step 6 — fix any mathtext corruption that escaped formula extraction.
    # This catches inline formulas Marker rendered as block-$$ (leading char
    # eaten) and orphaned \$ remnants.  Must happen before we write
    # converted.md so the final output contains correct LaTeX.
    converted_md = _fix_mathtext_corruption(converted_md)

    blocks_list = image_blocks + table_blocks + json_table_blocks + formula_blocks
    rows = image_rows + table_rows + json_table_rows + formula_rows
    converted_path = s3_dir / "converted.md"
    converted_path.write_text(converted_md, encoding="utf-8")

    blocks = {
        "schema_version": "1",
        "source_fingerprint": source_fingerprint,
        "placeholder_family": "@@BLOCK_START/END:v1@@",
        "blocks": blocks_list,
    }
    (s2_dir / "blocks.json").write_text(
        json.dumps(blocks, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    manifest = {
        "schema_version": "1",
        "source_fingerprint": source_fingerprint,
        "blocks_fingerprint": hashlib.sha256(
            (s2_dir / "blocks.json").read_bytes()
        ).hexdigest()[:16],
        "run_id": run_id,
        "converter_profile": "marker",
        "converter_input_ref": str(pdf_path),
        "rows": rows,
    }
    (s2_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    rewrite_audit = {
        "schema_version": "1",
        "source_fingerprint": source_fingerprint,
        "blocks_count": len(blocks_list),
        "allocations_count": len(rows),
        "placeholder_pair_count": len(rows),
        "stub_path": str(converted_path),
    }
    (s2_dir / "rewrite_audit.json").write_text(
        json.dumps(rewrite_audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    return {
        "converted_path": str(converted_path),
        "source_fingerprint": source_fingerprint,
        "blocks_path": str(s2_dir / "blocks.json"),
        "manifest_path": str(s2_dir / "manifest.json"),
        "rewrite_audit_path": str(s2_dir / "rewrite_audit.json"),
    }
