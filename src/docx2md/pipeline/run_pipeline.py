import json
import shutil
import re
from pathlib import Path
from typing import Callable, Optional
from datetime import datetime

from ..inventory.parser import parse_docx
from ..inventory.image_attachment import process_images_and_validate
from ..inventory.__main__ import export_debug_snapshot

from ..extraction.allocator import allocate_blocks
from ..extraction.s2_materialize import materialize_stub_and_converter_input
from ..extraction.s2_manifest import build_manifest, write_rewrite_audit_snapshot

from ..conversion.marker_wrapper import (
    MarkerExecutionError,
    convert_pdf_to_artifacts,
)
from ..conversion.docx_formula_adapter import (
    apply_formula_occurrences,
    extract_docx_formula_occurrences,
)
from ..conversion.pdf_adapter import adapt_pdf_outputs
from ..conversion.placeholder_scan import (
    write_placeholder_status,
    scan_placeholders,
)
from ..preflight import (
    MarkerAvailabilityError,
    describe_pdf_mode,
    get_pdf_preflight_config,
    require_pdf_preflight,
)

from ..restoration.s3_restore import restore_markdown
from ..restoration.s3_integrity import generate_integrity_and_review

from ..gates.hard_gates import evaluate_hard_gates
from ..gates.scoring import score_and_route
from ..gates.final_pack import build_final_pack
from ..gates.quality_gate import run_s5_if_enabled
from .engine import resolve_engine


ProgressCallback = Callable[[str, int, str], None]


def _convert_docx_to_md(docx_path: Path, output_path: Path) -> None:
    from ..conversion.markitdown_wrapper import convert_docx_to_md

    convert_docx_to_md(docx_path, output_path)


def _safe_mkdir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _timestamp() -> str:
    return datetime.utcnow().strftime("%Y%m%d_%H%M%S")


def run_pipeline(
    doc_path: Path,
    output_dir: Path,
    progress_cb: Optional[ProgressCallback] = None,
) -> dict[str, object]:
    """Run S1-S5 pipeline. Returns a dict with key output paths.

    Stages:
    - S1: Parse docx and extract bundles
    - S2: Allocate blocks and build manifest
    - S3: Convert to markdown and restore content
    - S4: Quality gates and scoring
    - S5: AI quality check (optional, requires LM Studio)
    """

    def report(stage: str, percent: int, message: str) -> None:
        if progress_cb:
            progress_cb(stage, percent, message)

    engine = resolve_engine(doc_path)
    pdf_mode = None

    _safe_mkdir(output_dir)
    s1_dir = output_dir / "s1"
    s2_dir = output_dir / "s2"
    s3_dir = output_dir / "s3"
    s4_dir = output_dir / "s4"
    s5_dir = output_dir / "s5"
    final_dir = output_dir / "final"

    _safe_mkdir(s1_dir)
    _safe_mkdir(s2_dir)
    _safe_mkdir(s3_dir)
    _safe_mkdir(s4_dir)
    _safe_mkdir(s5_dir)
    _safe_mkdir(final_dir)

    if engine == "docx":
        # S1
        report("S1", 5, "Parsing docx")
        parse_result = parse_docx(doc_path)
        bundles, defects = process_images_and_validate(doc_path, parse_result)
        parse_result.bundles = bundles
        parse_result.defects = defects
        export_debug_snapshot(parse_result, s1_dir / "s1_debug_snapshot.json")

        # S2
        report("S2", 25, "Allocating blocks")
        assets_dir = s2_dir / "assets"
        _safe_mkdir(assets_dir / "images")
        _safe_mkdir(assets_dir / "tables")
        allocations = allocate_blocks(
            doc_path, bundles, assets_dir, parse_result.source_fingerprint
        )
        allocations_path = s2_dir / "block_allocations.json"
        allocations_path.write_text(
            json.dumps([a.__dict__ for a in allocations], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        report("S2", 40, "Materializing stub")
        materialize_stub_and_converter_input(
            doc_path=doc_path,
            allocations_path=allocations_path,
            output_dir=s2_dir,
            source_fingerprint=parse_result.source_fingerprint,
        )

        report("S2", 55, "Writing manifest")
        build_manifest(
            blocks_path=s2_dir / "blocks.json",
            allocations_path=allocations_path,
            converter_input_ref=s2_dir / "converter_source.docx",
            output_path=s2_dir / "manifest.json",
        )
        write_rewrite_audit_snapshot(
            blocks_path=s2_dir / "blocks.json",
            allocations_path=allocations_path,
            stub_path=s2_dir / "content.stub.md",
            output_path=s2_dir / "rewrite_audit.json",
        )

        # S3
        report("S3", 65, "Converting docx")
        _convert_docx_to_md(s2_dir / "converter_source.docx", s3_dir / "converted.md")
        report("S3", 70, "Restoring DOCX formulas")
        apply_formula_occurrences(
            converted_path=s3_dir / "converted.md",
            blocks_path=s2_dir / "blocks.json",
            manifest_path=s2_dir / "manifest.json",
            rewrite_audit_path=s2_dir / "rewrite_audit.json",
            formulas_dir=s2_dir / "assets" / "formulas",
            occurrences=extract_docx_formula_occurrences(doc_path),
        )
    else:
        pdf_config = get_pdf_preflight_config()
        pdf_mode = describe_pdf_mode(pdf_config)
        if not pdf_config.enabled:
            raise RuntimeError(
                "PDF processing is disabled. Set DOCX2MD_PDF_ENABLED=true to enable the PDF engine."
            )
        try:
            require_pdf_preflight(pdf_config)
        except MarkerAvailabilityError as exc:
            raise RuntimeError(
                f"PDF preflight failed: {exc.get_user_message()}"
            ) from exc
        report("S1", 5, "Running Marker on PDF")
        raw_pdf_dir = s1_dir / "pdf_raw"
        try:
            wrapper_outputs = convert_pdf_to_artifacts(
                doc_path,
                raw_pdf_dir,
                config=pdf_config,
            )
        except MarkerExecutionError as exc:
            raise RuntimeError(f"PDF conversion failed: {exc}") from exc

        try:
            markdown_path = Path(wrapper_outputs["markdown_path"])
        except KeyError as exc:
            raise RuntimeError(
                "PDF conversion wrapper returned incomplete outputs: "
                "missing markdown_path"
            ) from exc
        json_path = None  # Marker does not produce JSON output
        artifact_dir = Path(str(wrapper_outputs.get("artifact_dir", raw_pdf_dir)))

        report("S2", 40, "Adapting PDF artifacts")
        try:
            adapt_pdf_outputs(
                pdf_path=doc_path,
                markdown_path=markdown_path,
                json_path=json_path,
                raw_output_dir=artifact_dir,
                s2_dir=s2_dir,
                s3_dir=s3_dir,
            )
        except RuntimeError as exc:
            raise RuntimeError(f"PDF artifact adaptation failed: {exc}") from exc
    placeholder_status = write_placeholder_status(
        s3_dir / "converted.md", s3_dir / "placeholder_status.json"
    )

    # Survival check (second conversion)
    if engine == "docx":
        _convert_docx_to_md(s2_dir / "converter_source.docx", s3_dir / "converted.md")
        apply_formula_occurrences(
            converted_path=s3_dir / "converted.md",
            blocks_path=s2_dir / "blocks.json",
            manifest_path=s2_dir / "manifest.json",
            rewrite_audit_path=s2_dir / "rewrite_audit.json",
            formulas_dir=s2_dir / "assets" / "formulas",
            occurrences=extract_docx_formula_occurrences(doc_path),
        )
    placeholder_status_2 = scan_placeholders(
        (s3_dir / "converted.md").read_text(encoding="utf-8")
    )
    survival = {
        "token_count_match": placeholder_status["token_count"]
        == placeholder_status_2["token_count"],
        "orphans_match": placeholder_status["orphans"]
        == placeholder_status_2["orphans"],
        "duplicates_match": placeholder_status["duplicates"]
        == placeholder_status_2["duplicates"],
        "survival_ok": placeholder_status == placeholder_status_2,
    }
    (s3_dir / "placeholder_survival.json").write_text(
        json.dumps(survival, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    report("S3", 75, "Restoring markdown")
    restore_markdown(
        converted_path=s3_dir / "converted.md",
        blocks_path=s2_dir / "blocks.json",
        manifest_path=s2_dir / "manifest.json",
        output_path=s3_dir / "restored.md",
        diagnostics_path=s3_dir / "restore_diagnostics.json",
    )

    report("S3", 85, "Generating integrity report")
    generate_integrity_and_review(
        restored_path=s3_dir / "restored.md",
        blocks_path=s2_dir / "blocks.json",
        manifest_path=s2_dir / "manifest.json",
        integrity_path=s3_dir / "integrity_report.json",
        review_list_path=s3_dir / "review_list.json",
    )

    # S4
    report("S4", 90, "Evaluating gates")
    evaluate_hard_gates(
        blocks_path=s2_dir / "blocks.json",
        manifest_path=s2_dir / "manifest.json",
        integrity_path=s3_dir / "integrity_report.json",
        output_path=s4_dir / "gate_result.json",
    )
    score_and_route(
        gate_result_path=s4_dir / "gate_result.json",
        integrity_path=s3_dir / "integrity_report.json",
        review_list_path=s3_dir / "review_list.json",
        output_score_path=s4_dir / "score_bundle.json",
        output_route_path=s4_dir / "routing_decision.json",
    )

    report("S4", 95, "Building final pack")
    build_final_pack(output_dir)

    # S5: AI Quality Check (optional)
    report("S5", 97, "Running AI quality check")
    s5_result = run_s5_if_enabled(output_dir, verbose=True)

    report("S4", 98, "Preparing user output")
    _prepare_user_output(doc_path, output_dir, s2_dir, s3_dir)

    report("S4", 100, "Done")

    # FINAL OUTPUT VERIFICATION: Confirm the final markdown file exists and is valid
    final_md_verify = output_dir / f"{output_dir.name}.md"
    if not final_md_verify.exists():
        raise RuntimeError(
            f"CRITICAL: Final output file does not exist: {final_md_verify}. "
            f"Pipeline completed but output was not generated."
        )

    final_md_size = final_md_verify.stat().st_size
    if final_md_size == 0:
        raise RuntimeError(
            f"CRITICAL: Final output file is empty (0 bytes): {final_md_verify}. "
            f"Pipeline completed but generated empty output."
        )

    return {
        "engine": engine,
        "pdf_mode": pdf_mode,
        "output_dir": str(output_dir),
        "pictures_dir": str(output_dir / "picturs"),
        "s1_dir": str(s1_dir),
        "s2_dir": str(s2_dir),
        "s3_dir": str(s3_dir),
        "s4_dir": str(s4_dir),
        "s5_dir": str(output_dir / "s5"),
        "final_dir": str(final_dir),
        "final_md": str(final_md_verify),
        "final_md_size": final_md_size,
        "output_verified": True,
    }


def _prepare_user_output(
    doc_path: Path,
    output_dir: Path,
    s2_dir: Path,
    s3_dir: Path,
) -> None:
    final_name = output_dir.name
    restored_path = s3_dir / "restored.md"
    if not restored_path.exists():
        raise RuntimeError(f"Missing restored markdown: {restored_path}")

    content = restored_path.read_text(encoding="utf-8")
    content = content.replace("../s2/assets/images/", "picturs/")
    content = content.replace("..\\s2\\assets\\images\\", "picturs/")

    final_md_path = output_dir / f"{final_name}.md"
    final_md_path.write_text(content, encoding="utf-8")

    # CRITICAL: Verify file was actually created
    if not final_md_path.exists():
        raise RuntimeError(
            f"OUTPUT VERIFICATION FAILED: Expected file was not created: {final_md_path}. "
            f"This is a critical error - the pipeline claimed to generate output but the file does not exist."
        )

    # Additional verification: check file size is > 0
    file_size = final_md_path.stat().st_size
    if file_size == 0:
        raise RuntimeError(
            f"OUTPUT VERIFICATION FAILED: Generated file is empty (0 bytes): {final_md_path}. "
            f"The file exists but contains no data."
        )

    pictures_dir = output_dir / "picturs"
    pictures_dir.mkdir(parents=True, exist_ok=True)
    images_dir = s2_dir / "assets" / "images"
    if images_dir.exists():
        for image_path in images_dir.iterdir():
            if image_path.is_file():
                shutil.copy2(image_path, pictures_dir / image_path.name)

    meta_dir = output_dir / "_meta"
    meta_dir.mkdir(parents=True, exist_ok=True)
    for stage_dir in (
        output_dir / "s1",
        output_dir / "s2",
        output_dir / "s3",
        output_dir / "s4",
        output_dir / "final",
    ):
        if stage_dir.exists():
            shutil.move(str(stage_dir), meta_dir / stage_dir.name)

    _generate_audit_report(output_dir, meta_dir)
    _generate_llm_bundle(output_dir, meta_dir)
    _write_llm_prompt(meta_dir)


def _safe_read_json(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _map_context(lines: list[str], evidence: str) -> dict[str, object]:
    if not lines:
        return {"line": 1, "before": "", "center": "", "after": ""}
    if evidence:
        for idx, line in enumerate(lines):
            if evidence in line:
                return {
                    "line": idx + 1,
                    "before": lines[idx - 1] if idx > 0 else "",
                    "center": line,
                    "after": lines[idx + 1] if idx + 1 < len(lines) else "",
                }
    return {
        "line": 1,
        "before": "",
        "center": lines[0] if lines else "",
        "after": lines[1] if len(lines) > 1 else "",
    }


def _generate_audit_report(output_dir: Path, meta_dir: Path) -> None:
    s3_dir = meta_dir / "s3"
    s4_dir = meta_dir / "s4"
    final_md = output_dir / f"{output_dir.name}.md"

    integrity = _safe_read_json(s3_dir / "integrity_report.json")
    review_list = _safe_read_json(s3_dir / "review_list.json")
    placeholder_status = _safe_read_json(s3_dir / "placeholder_status.json")
    restore_diag = _safe_read_json(s3_dir / "restore_diagnostics.json")
    gate_result = _safe_read_json(s4_dir / "gate_result.json")

    high_risk = []
    low_risk = []

    defects = integrity.get("defects", []) if isinstance(integrity, dict) else []
    for defect in defects if isinstance(defects, list) else []:
        code = defect.get("defect_code")
        severity = defect.get("severity")
        evidence = defect.get("evidence")
        entry = {
            "type": "defect",
            "defect_code": code,
            "severity": severity,
            "evidence": evidence,
        }
        if severity == "fail":
            high_risk.append(entry)
        else:
            low_risk.append(entry)

    review_entries = (
        review_list.get("review_entries", []) if isinstance(review_list, dict) else []
    )
    for entry in review_entries if isinstance(review_entries, list) else []:
        high_risk.append(
            {
                "type": "review",
                "review_type": entry.get("review_type"),
                "block_id": entry.get("block_id"),
                "suggested_action": entry.get("suggested_action"),
            }
        )

    if isinstance(placeholder_status, dict) and (
        placeholder_status.get("orphans") or placeholder_status.get("duplicates")
    ):
        high_risk.append(
            {
                "type": "placeholder_anomaly",
                "orphans": placeholder_status.get("orphans"),
                "duplicates": placeholder_status.get("duplicates"),
            }
        )

    if isinstance(restore_diag, dict) and restore_diag.get("unresolved_tokens"):
        high_risk.append(
            {
                "type": "unresolved_tokens",
                "message": "Unresolved placeholders remain in restored output",
            }
        )

    if isinstance(gate_result, dict) and gate_result.get("status") == "fail":
        high_risk.append(
            {
                "type": "gate_fail",
                "failures": gate_result.get("failures"),
            }
        )

    # Low risk formatting checks
    if final_md.exists():
        lines = final_md.read_text(encoding="utf-8").splitlines()
        blank_runs = []
        run_start = None
        for idx, line in enumerate(lines, 1):
            if line.strip() == "":
                if run_start is None:
                    run_start = idx
            else:
                if run_start is not None and idx - run_start >= 3:
                    blank_runs.append({"start": run_start, "end": idx - 1})
                run_start = None
        if run_start is not None and len(lines) + 1 - run_start >= 3:
            blank_runs.append({"start": run_start, "end": len(lines)})

        if blank_runs:
            low_risk.append(
                {
                    "type": "formatting_extra_blank_lines",
                    "runs": blank_runs[:10],
                    "note": "Multiple consecutive blank lines detected",
                }
            )

        trailing_spaces = []
        for idx, line in enumerate(lines, 1):
            if line.endswith(" "):
                trailing_spaces.append(idx)
        if trailing_spaces:
            low_risk.append(
                {
                    "type": "formatting_trailing_spaces",
                    "lines": trailing_spaces[:20],
                }
            )

        escaped_blanks = []
        for idx, line in enumerate(lines, 1):
            if re.search(r"(?:\\_){2,}", line):
                escaped_blanks.append(idx)
        if escaped_blanks:
            low_risk.append(
                {
                    "type": "formatting_escaped_underscores",
                    "lines": escaped_blanks[:20],
                    "note": "Escaped underscores found (possible formatting artifacts)",
                }
            )

    audit = {
        "schema_version": "1",
        "output_root": str(output_dir),
        "final_md": str(final_md),
        "high_risk_count": len(high_risk),
        "low_risk_count": len(low_risk),
        "high_risk": high_risk,
        "low_risk": low_risk,
        "summary": {
            "blocks_count": integrity.get("blocks_count"),
            "extracted_count": integrity.get("extracted_count"),
            "restored_count": integrity.get("restored_count"),
            "failed_count": integrity.get("failed_count"),
            "review_needed_count": integrity.get("review_needed_count"),
        },
    }

    (meta_dir / "audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _generate_llm_bundle(output_dir: Path, meta_dir: Path) -> None:
    s2_dir = meta_dir / "s2"
    s3_dir = meta_dir / "s3"
    s4_dir = meta_dir / "s4"
    final_md = output_dir / f"{output_dir.name}.md"
    lines = (
        final_md.read_text(encoding="utf-8").splitlines() if final_md.exists() else []
    )

    blocks = _safe_read_json(s2_dir / "blocks.json")
    manifest = _safe_read_json(s2_dir / "manifest.json")
    integrity = _safe_read_json(s3_dir / "integrity_report.json")
    review_list = _safe_read_json(s3_dir / "review_list.json")
    placeholder_status = _safe_read_json(s3_dir / "placeholder_status.json")
    restore_diag = _safe_read_json(s3_dir / "restore_diagnostics.json")
    gate_result = _safe_read_json(s4_dir / "gate_result.json")

    block_list = blocks.get("blocks", []) if isinstance(blocks, dict) else []
    row_list = manifest.get("rows", []) if isinstance(manifest, dict) else []
    if not isinstance(row_list, list):
        row_list = []
    row_map = {}
    for row in row_list:
        if isinstance(row, dict) and row.get("block_id"):
            row_map[row.get("block_id")] = row

    def _find_line_by_token(token: str) -> int | None:
        if not token:
            return None
        for idx, line in enumerate(lines, 1):
            if token in line:
                return idx
        return None

    block_locations = []
    for block in block_list if isinstance(block_list, list) else []:
        if not isinstance(block, dict):
            continue
        block_id = block.get("block_id")
        row = row_map.get(block_id, {}) if block_id else {}
        payload_ref = row.get("payload_ref") if isinstance(row, dict) else None
        payload_name = Path(str(payload_ref)).name if payload_ref else ""
        token = f"picturs/{payload_name}" if payload_name else ""
        line_match = _find_line_by_token(token) if token else None
        evidence = (
            block.get("pre_context")
            or block.get("post_context")
            or block.get("structural_summary")
            or block_id
            or ""
        )
        evidence_str = str(evidence) if evidence is not None else ""
        if line_match:
            before = lines[line_match - 2] if line_match > 1 else ""
            center = lines[line_match - 1] if line_match <= len(lines) else ""
            after = lines[line_match] if line_match < len(lines) else ""
            ctx = {
                "line": line_match,
                "before": before,
                "center": center,
                "after": after,
            }
        else:
            ctx = _map_context(lines, evidence_str)
        block_locations.append(
            {
                "block_id": block_id,
                "block_type": block.get("block_type"),
                "payload_ref": payload_ref,
                "restore_strategy": row.get("resolved_restore_strategy")
                if isinstance(row, dict)
                else None,
                "evidence": evidence_str,
                "line": ctx["line"],
                "context_before": ctx["before"],
                "context_line": ctx["center"],
                "context_after": ctx["after"],
            }
        )

    risk_locations = []
    defects = integrity.get("defects", []) if isinstance(integrity, dict) else []
    for defect in defects if isinstance(defects, list) else []:
        evidence = defect.get("evidence", "") or defect.get("defect_code", "")
        ctx = _map_context(lines, str(evidence))
        risk_locations.append(
            {
                "source": "defect",
                "severity": defect.get("severity"),
                "defect_code": defect.get("defect_code"),
                "evidence": evidence,
                "line": ctx["line"],
                "context_before": ctx["before"],
                "context_line": ctx["center"],
                "context_after": ctx["after"],
            }
        )

    review_entries = (
        review_list.get("review_entries", []) if isinstance(review_list, dict) else []
    )
    for entry in review_entries if isinstance(review_entries, list) else []:
        evidence = entry.get("context_summary", "")
        ctx = _map_context(lines, str(evidence))
        risk_locations.append(
            {
                "source": "review",
                "severity": "hold",
                "review_type": entry.get("review_type"),
                "block_id": entry.get("block_id"),
                "evidence": evidence,
                "line": ctx["line"],
                "context_before": ctx["before"],
                "context_line": ctx["center"],
                "context_after": ctx["after"],
            }
        )

    if isinstance(placeholder_status, dict) and (
        placeholder_status.get("orphans") or placeholder_status.get("duplicates")
    ):
        ctx = _map_context(lines, "placeholder_anomaly")
        risk_locations.append(
            {
                "source": "placeholder",
                "severity": "fail",
                "orphans": placeholder_status.get("orphans"),
                "duplicates": placeholder_status.get("duplicates"),
                "line": ctx["line"],
                "context_before": ctx["before"],
                "context_line": ctx["center"],
                "context_after": ctx["after"],
            }
        )

    if isinstance(restore_diag, dict) and restore_diag.get("unresolved_tokens"):
        ctx = _map_context(lines, "@@BLOCK")
        risk_locations.append(
            {
                "source": "restore",
                "severity": "fail",
                "evidence": "Unresolved placeholders remain in output",
                "line": ctx["line"],
                "context_before": ctx["before"],
                "context_line": ctx["center"],
                "context_after": ctx["after"],
            }
        )

    if isinstance(gate_result, dict) and gate_result.get("status") == "fail":
        risk_locations.append(
            {
                "source": "gate",
                "severity": "fail",
                "failures": gate_result.get("failures"),
            }
        )

    pictures_dir = output_dir / "picturs"
    pictures = []
    if pictures_dir.exists():
        pictures = [p.name for p in pictures_dir.iterdir() if p.is_file()]

    bundle = {
        "schema_version": "1",
        "output_root": str(output_dir),
        "final_md": str(final_md),
        "pictures_dir": str(pictures_dir),
        "pictures": pictures,
        "paths": {
            "blocks": str(s2_dir / "blocks.json"),
            "manifest": str(s2_dir / "manifest.json"),
            "integrity_report": str(s3_dir / "integrity_report.json"),
            "review_list": str(s3_dir / "review_list.json"),
            "placeholder_status": str(s3_dir / "placeholder_status.json"),
            "restore_diagnostics": str(s3_dir / "restore_diagnostics.json"),
            "gate_result": str(s4_dir / "gate_result.json"),
        },
        "block_locations": block_locations,
        "risk_locations": risk_locations,
    }

    (meta_dir / "llm_bundle.json").write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _write_llm_prompt(meta_dir: Path) -> None:
    prompt = r"""You are a strict markdown repair assistant.

Allowed actions ONLY:
1) Insert missing image links in markdown using files under picturs/
2) Replace unresolved placeholder tokens with correct image/table links
3) Fix escaped blank markers (e.g., \_\_\_ -> ___)
4) Fix simple formatting (extra blank lines, trailing spaces)

Forbidden actions:
- Do NOT rewrite or paraphrase content
- Do NOT reorder questions or fields
- Do NOT delete any content
- Do NOT infer answers or add new text

Input evidence files (read-only):
- _meta/llm_bundle.json (locations + evidence + image list)
- _meta/s3/restored.md (source to edit)
- picturs/ (image files)

Output strictly as JSON with actions list:
{
  "actions": [
    {
      "type": "replace" | "insert_after_line" | "delete_line",
      "line": <line_number>,
      "old": "...",
      "new": "...",
      "reason": "..."
    }
  ]
}

Rules:
- Every action must reference a line number from llm_bundle.json
- Use only relative image paths: picturs/<filename>
- If location is ambiguous, return no action and explain why in reason
"""
    (meta_dir / "llm_prompt.txt").write_text(prompt, encoding="utf-8")
