"""S5 Quality Gate - AI-powered quality checking.

This is the S5 stage in the pipeline that:
1. Checks if LM Studio is available
2. Runs quality checking on each bundle
3. Optionally auto-fixes issues
4. Generates quality report
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, List, Dict, Any

from ..llm.types import (
    QualityCheckConfig,
    BundleQualityReport,
    QUALITY_CHECK_SCHEMA_VERSION,
)
from ..llm.config import QualityCheckAvailability
from ..llm.client import LMStudioClient, LMStudioUnavailableError
from ..llm.quality_agent import QualityAgent
from ..llm.content_fixer import ContentFixer, FixResult

logger = logging.getLogger(__name__)


@dataclass
class S5Result:
    """Result of S5 quality gate execution."""

    status: str  # "skipped" | "passed" | "issues_found" | "error"
    schema_version: str = QUALITY_CHECK_SCHEMA_VERSION

    # Stats
    total_bundles_checked: int = 0
    bundles_with_issues: int = 0
    total_issues: int = 0
    high_issues: int = 0
    medium_issues: int = 0
    low_issues: int = 0
    auto_fixed: int = 0
    manual_fix_required: int = 0

    # Reports
    bundle_reports: List[Dict] = field(default_factory=list)
    fixed_markdown: Optional[str] = None

    # Error info
    error_message: Optional[str] = None
    skipped_reason: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "schema_version": self.schema_version,
            "status": self.status,
            "stats": {
                "total_bundles_checked": self.total_bundles_checked,
                "bundles_with_issues": self.bundles_with_issues,
                "total_issues": self.total_issues,
                "high_issues": self.high_issues,
                "medium_issues": self.medium_issues,
                "low_issues": self.low_issues,
                "auto_fixed": self.auto_fixed,
                "manual_fix_required": self.manual_fix_required,
            },
            "bundle_reports": self.bundle_reports,
            "error_message": self.error_message,
            "skipped_reason": self.skipped_reason,
        }


def _load_json(path: Path) -> dict:
    """Load JSON from file."""
    return json.loads(path.read_text(encoding="utf-8"))


def run_s5_quality_gate(
    output_dir: Path,
    config: Optional[QualityCheckConfig] = None,
    verbose: bool = True,
) -> S5Result:
    """Run S5 quality gate on the pipeline output.

    Args:
        output_dir: Pipeline output directory (contains s1, s2, s3, s4)
        config: Quality check configuration
        verbose: Whether to log progress

    Returns:
        S5Result with quality report
    """
    config = config or QualityCheckConfig()

    # Check availability
    availability = QualityCheckAvailability(config)

    if not availability.is_enabled:
        if verbose:
            logger.info("Quality checking is disabled in configuration")
        return S5Result(
            status="skipped",
            skipped_reason="disabled_in_config",
        )

    if not availability.check_availability():
        if verbose:
            logger.warning("LM Studio not available, skipping S5 quality gate")
        return S5Result(
            status="skipped",
            skipped_reason="lm_studio_unavailable",
        )

    # Get client
    try:
        client = availability.get_client()
    except LMStudioUnavailableError as e:
        logger.error(f"Failed to get LM Studio client: {e}")
        return S5Result(
            status="error",
            error_message=str(e),
        )

    # Load necessary data
    s3_dir = output_dir / "s3"
    s2_dir = output_dir / "s2"

    if not s3_dir.exists():
        return S5Result(
            status="error",
            error_message="S3 directory not found",
        )

    # Load restored markdown
    restored_md_path = s3_dir / "restored.md"
    if not restored_md_path.exists():
        return S5Result(
            status="error",
            error_message="restored.md not found",
        )

    restored_md = restored_md_path.read_text(encoding="utf-8")

    # Load blocks for bundle info
    blocks_path = s2_dir / "blocks.json"
    blocks = _load_json(blocks_path) if blocks_path.exists() else {"blocks": []}

    # Load manifest for allocations
    manifest_path = s2_dir / "manifest.json"
    manifest = _load_json(manifest_path) if manifest_path.exists() else {"rows": []}

    # Extract bundles from blocks
    bundles_data = []
    for block in blocks.get("blocks", []):
        if block.get("block_type") == "bundle":
            bundles_data.append(
                {
                    "id": block.get("block_id"),
                    "order": block.get("bundle_order", 0),
                    "fields": block.get("fields", {}),
                }
            )

    if not bundles_data:
        # Try to get bundles from manifest
        bundle_ids = set()
        for row in manifest.get("rows", []):
            bundle_id = row.get("bundle_id")
            if bundle_id:
                bundle_ids.add(bundle_id)

        bundles_data = [{"id": bid, "order": i} for i, bid in enumerate(bundle_ids)]

    # Create agents
    quality_agent = QualityAgent(client=client, config=config)
    content_fixer = ContentFixer(client=client, config=config)

    # Run quality check on each bundle
    result = S5Result(status="passed")
    result.total_bundles_checked = len(bundles_data)

    current_md = restored_md

    for bundle_data in bundles_data:
        bundle_id = bundle_data["id"]

        if verbose:
            logger.info(f"Checking bundle: {bundle_id}")

        # Get original fields
        original_fields = bundle_data.get("fields", {})

        # Get images info for this bundle
        bundle_images = _get_bundle_images(bundle_id, manifest)

        # Run quality check
        report = quality_agent.check_bundle(
            bundle_id=bundle_id,
            bundle_order=bundle_data.get("order", 0),
            original_fields=original_fields,
            converted_content=current_md,
            images_info=bundle_images,
        )

        # Update stats
        result.total_bundles_checked += 1
        if report.has_issues:
            result.bundles_with_issues += 1
            result.total_issues += report.total_issues
            result.high_issues += report.high_count
            result.medium_issues += report.medium_count
            result.low_issues += report.low_count

        # Add report
        result.bundle_reports.append(report.to_dict())

        # Fix issues if any and auto-fix enabled
        if report.has_issues and report.auto_fixable_count > 0:
            fix_result = content_fixer.fix_bundle(
                markdown=current_md,
                issues=report.issues,
            )

            if fix_result.success and fix_result.fixed_markdown:
                current_md = fix_result.fixed_markdown
                result.auto_fixed += len(fix_result.auto_fixed)
                result.manual_fix_required += len(fix_result.manual_fix_required)

    # Update final status
    if result.total_issues > 0:
        result.status = "issues_found"

    result.fixed_markdown = current_md

    # Save report
    s5_dir = output_dir / "s5"
    s5_dir.mkdir(parents=True, exist_ok=True)

    report_path = s5_dir / "quality_report.json"
    report_path.write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Save fixed markdown
    if current_md != restored_md:
        fixed_path = s5_dir / "fixed.md"
        fixed_path.write_text(current_md, encoding="utf-8")

    if verbose:
        logger.info(
            f"S5 Quality Gate: {result.status} "
            f"(bundles: {result.total_bundles_checked}, "
            f"issues: {result.total_issues}, "
            f"auto_fixed: {result.auto_fixed})"
        )

    return result


def _get_bundle_images(
    bundle_id: str,
    manifest: dict,
) -> List[Dict]:
    """Get images for a specific bundle from manifest."""
    images = []

    for row in manifest.get("rows", []):
        if row.get("bundle_id") == bundle_id and row.get("block_type") == "image":
            images.append(
                {
                    "block_id": row.get("block_id"),
                    "position": row.get("position", {}),
                }
            )

    return images


def run_s5_if_enabled(
    output_dir: Path,
    config: Optional[QualityCheckConfig] = None,
    verbose: bool = True,
) -> S5Result:
    """Run S5 quality gate if enabled, with graceful handling.

    This function always returns a valid result, even if S5 is skipped.

    Args:
        output_dir: Pipeline output directory
        config: Quality check configuration
        verbose: Whether to log progress

    Returns:
        S5Result (may be skipped status)
    """
    try:
        return run_s5_quality_gate(output_dir, config, verbose)
    except Exception as e:
        logger.exception(f"S5 quality gate failed: {e}")
        return S5Result(
            status="error",
            error_message=str(e),
        )
