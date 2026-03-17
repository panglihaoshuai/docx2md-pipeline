"""LLM Quality Check Types.

Defines data structures for AI-powered quality checking in the S5 stage.
"""

from dataclasses import dataclass, field
from typing import Literal, Optional
from enum import Enum


class IssueType(Enum):
    """Types of issues that can be detected during quality checking."""

    # Image related
    IMAGE_MISSING = "IMAGE_MISSING"  # Image referenced but not found
    IMAGE_DRIFT = "IMAGE_DRIFT"  # Image position shifted from original
    IMAGE_DISTORTED = "IMAGE_DISTORTED"  # Image rendered incorrectly

    # Content related
    CONTENT_MISSING = "CONTENT_MISSING"  # Original content not in converted output
    CONTENT_DISTORTED = (
        "CONTENT_DISTORTED"  # Content incorrectly converted (e.g., garbled formula)
    )
    CONTENT_TRUNCATED = "CONTENT_TRUNCATED"  # Content partially lost

    # Table related
    TABLE_MISSING = "TABLE_MISSING"
    TABLE_DISTORTED = "TABLE_DISTORTED"

    # Format related
    FORMAT_ERROR = "FORMAT_ERROR"  # Structural issues


class Severity(Enum):
    """Severity level for detected issues."""

    HIGH = "high"  # Makes content completely unusable
    MEDIUM = "medium"  # Affects usage but still functional
    LOW = "low"  # Doesn't affect usage but could be improved


# Severity mapping for each issue type
DEFAULT_SEVERITY_MAP = {
    IssueType.IMAGE_MISSING: Severity.HIGH,
    IssueType.CONTENT_MISSING: Severity.HIGH,
    IssueType.IMAGE_DRIFT: Severity.MEDIUM,
    IssueType.CONTENT_DISTORTED: Severity.MEDIUM,
    IssueType.CONTENT_TRUNCATED: Severity.MEDIUM,
    IssueType.TABLE_MISSING: Severity.HIGH,
    IssueType.TABLE_DISTORTED: Severity.MEDIUM,
    IssueType.FORMAT_ERROR: Severity.LOW,
}


@dataclass
class QualityIssue:
    """A single quality issue detected in a bundle."""

    issue_type: IssueType
    severity: Severity
    location: str  # e.g., "line 15", "题干第3段"
    description: str

    # Optional fields after
    field_label: Optional[str] = None  # e.g., "题干", "选项"
    original_content: Optional[str] = None
    converted_content: Optional[str] = None

    # Fix info
    cause: Optional[str] = None  # Root cause analysis
    can_auto_fix: bool = False
    fix_suggestion: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "issue_type": self.issue_type.value,
            "severity": self.severity.value,
            "location": self.location,
            "field_label": self.field_label,
            "description": self.description,
            "original_content": self.original_content,
            "converted_content": self.convert_content_to_dict(),
            "cause": self.cause,
            "can_auto_fix": self.can_auto_fix,
            "fix_suggestion": self.fix_suggestion,
        }

    def convert_content_to_dict(self) -> Optional[dict]:
        """Convert content to dict format for LLM."""
        if not self.original_content and not self.converted_content:
            return None
        return {
            "original": self.original_content,
            "converted": self.converted_content,
        }


@dataclass
class BundleQualityReport:
    """Quality report for a single bundle (question)."""

    bundle_id: str
    bundle_order: int

    # Analysis results
    has_issues: bool = False
    issues: list[QualityIssue] = field(default_factory=list)

    # Summary
    total_issues: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    auto_fixable_count: int = 0
    manual_fix_required_count: int = 0

    def add_issue(self, issue: QualityIssue) -> None:
        """Add an issue and update counts."""
        self.issues.append(issue)
        self.has_issues = True
        self.total_issues += 1

        if issue.severity == Severity.HIGH:
            self.high_count += 1
        elif issue.severity == Severity.MEDIUM:
            self.medium_count += 1
        else:
            self.low_count += 1

        if issue.can_auto_fix:
            self.auto_fixable_count += 1
        else:
            self.manual_fix_required_count += 1

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "bundle_id": self.bundle_id,
            "bundle_order": self.bundle_order,
            "has_issues": self.has_issues,
            "issues": [i.to_dict() for i in self.issues],
            "summary": {
                "total_issues": self.total_issues,
                "high": self.high_count,
                "medium": self.medium_count,
                "low": self.low_count,
                "auto_fixable": self.auto_fixable_count,
                "manual_fix_required": self.manual_fix_required_count,
            },
        }


@dataclass
class QualityCheckConfig:
    """Configuration for quality checking."""

    # LM Studio settings
    base_url: str = "http://localhost:1234/v1"
    model: str = "glm-4.6v-flash"
    temperature: float = 0.3
    max_tokens: int = 4096
    timeout: int = 30  # seconds

    # Behavior settings
    check_every_bundle: bool = True
    auto_fix_high: bool = True
    auto_fix_medium: bool = True
    auto_fix_low: bool = False  # Disabled by default

    # What to check
    check_image_position: bool = True
    check_content_integrity: bool = True
    check_table_accuracy: bool = True

    def is_enabled(self) -> bool:
        """Check if quality checking is enabled."""
        return self.check_every_bundle

    def should_auto_fix(self, severity: Severity) -> bool:
        """Check if an issue of given severity should be auto-fixed."""
        if severity == Severity.HIGH:
            return self.auto_fix_high
        elif severity == Severity.MEDIUM:
            return self.auto_fix_medium
        else:
            return self.auto_fix_low


# Schema version for compatibility
QUALITY_CHECK_SCHEMA_VERSION = "1.0.0"
