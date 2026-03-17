"""Quality Agent - AI-powered quality checking for bundles.

Uses LLM to analyze each bundle (question) and detect:
- Image drift
- Content missing
- Content distorted
- Other quality issues
"""

import json
import logging
from pathlib import Path
from typing import Optional, List, Dict, Any

from .client import LMStudioClient, LMStudioError
from .types import (
    QualityIssue,
    IssueType,
    Severity,
    DEFAULT_SEVERITY_MAP,
    BundleQualityReport,
    QualityCheckConfig,
)

logger = logging.getLogger(__name__)


# System prompt for quality checking
QUALITY_CHECK_SYSTEM_PROMPT = """## 角色
你是一个专业的教育文档质量检查员。你的任务是对比原始 docx 和转换后的 markdown，确保每个题目的转换质量。

## 检查范围
- 只检查 Bundle（题目）级别
- 忽略空格、空行等格式差异
- 关注内容完整性，不关注格式噪音

## 输出要求
必须返回 JSON 格式，不要返回其他内容。

## JSON 格式
```json
{
  "has_issues": true/false,
  "issues": [
    {
      "issue_type": "IMAGE_DRIFT | CONTENT_MISSING | CONTENT_DISTORTED | IMAGE_MISSING | TABLE_MISSING",
      "severity": "high | medium | low",
      "location": "具体位置描述",
      "description": "问题描述",
      "cause": "产生原因分析（可选）",
      "can_auto_fix": true/false,
      "fix_suggestion": "修复建议（可选）"
    }
  ]
}
```

## 检查规则
1. 只报告真正的问题，忽略空格/空行差异
2. 如果没有问题，返回 has_issues: false，issues: []
3. IMAGE_DRIFT: 图片位置与原文不符
4. CONTENT_MISSING: 原文有内容但转换后丢失
5. CONTENT_DISTORTED: 内容被错误转换（如公式乱码）
6. IMAGE_MISSING: 图片缺失
7. severity 判断：
   - high: 导致内容完全不可用（如图片丢失、关键文字缺失）
   - medium: 影响使用但可工作（如图片位置漂移）
   - low: 不影响使用但可改进（如格式微小差异）"""


def build_bundle_check_prompt(
    bundle_id: str,
    original_fields: Dict[str, str],
    converted_content: str,
    images_info: Optional[List[Dict]] = None,
) -> List[Dict]:
    """Build the prompt for checking a single bundle.

    Args:
        bundle_id: Bundle identifier
        original_fields: Original field contents {field_label: content}
        converted_content: Converted markdown content
        images_info: Optional image position info

    Returns:
        List of message dictionaries for LLM
    """
    # Format original fields
    fields_text = "\n".join(
        [f"### {label}\n{content}" for label, content in original_fields.items()]
    )

    # Format images info if provided
    images_text = ""
    if images_info:
        images_text = "\n### 图片信息\n" + json.dumps(
            images_info, ensure_ascii=False, indent=2
        )

    user_content = f"""## Bundle ID: {bundle_id}

## 原始字段
{fields_text}
{images_text}

## 转换后 Markdown
{converted_content}

请检查上述转换结果是否存在问题。
"""

    return [
        {"role": "system", "content": QUALITY_CHECK_SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def parse_llm_response(response_text: str) -> Dict[str, Any]:
    """Parse LLM response into structured data.

    Args:
        response_text: Raw response from LLM

    Returns:
        Parsed dictionary with has_issues and issues

    Raises:
        ValueError: If response cannot be parsed
    """
    # Try to extract JSON from response
    text = response_text.strip()

    # Handle markdown code blocks
    if "```json" in text:
        text = text.split("```json")[1].split("```")[0]
    elif "```" in text:
        text = text.split("```")[1].split("```")[0]

    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse LLM response: {e}")
        logger.debug(f"Response text: {text[:500]}")
        raise ValueError(f"Invalid JSON response: {e}") from e


def parse_issues_from_llm(
    bundle_id: str,
    llm_result: Dict[str, Any],
    original_fields: Dict[str, str],
    converted_content: str,
) -> BundleQualityReport:
    """Parse LLM result into BundleQualityReport.

    Args:
        bundle_id: Bundle identifier
        llm_result: Parsed LLM response
        original_fields: Original fields for reference
        converted_content: Converted content for reference

    Returns:
        BundleQualityReport
    """
    report = BundleQualityReport(
        bundle_id=bundle_id,
        bundle_order=0,  # Will be set by caller
    )

    has_issues = llm_result.get("has_issues", False)
    report.has_issues = has_issues

    if not has_issues:
        return report

    # Parse issues
    for issue_data in llm_result.get("issues", []):
        try:
            # Get issue type
            issue_type_str = issue_data.get("issue_type", "")
            issue_type = IssueType(issue_type_str)

            # Get severity
            severity_str = issue_data.get("severity", "medium")
            severity = Severity(severity_str)

            # Override with default if not specified
            if severity_str not in ("high", "medium", "low"):
                severity = DEFAULT_SEVERITY_MAP.get(issue_type, Severity.MEDIUM)

            # Create issue
            issue = QualityIssue(
                issue_type=issue_type,
                severity=severity,
                location=issue_data.get("location", "unknown"),
                description=issue_data.get("description", ""),
                field_label=issue_data.get("field_label"),
                cause=issue_data.get("cause"),
                can_auto_fix=issue_data.get("can_auto_fix", False),
                fix_suggestion=issue_data.get("fix_suggestion"),
                original_content=None,  # Not provided by LLM
                converted_content=None,  # Not provided by LLM
            )

            report.add_issue(issue)

        except (ValueError, KeyError) as e:
            logger.warning(f"Failed to parse issue: {issue_data}, error: {e}")
            continue

    return report


class QualityAgent:
    """AI-powered quality checking agent."""

    def __init__(
        self,
        client: LMStudioClient,
        config: Optional[QualityCheckConfig] = None,
    ):
        self.client = client
        self.config = config or QualityCheckConfig()

    def check_bundle(
        self,
        bundle_id: str,
        bundle_order: int,
        original_fields: Dict[str, str],
        converted_content: str,
        images_info: Optional[List[Dict]] = None,
    ) -> BundleQualityReport:
        """Check a single bundle for quality issues.

        Args:
            bundle_id: Bundle identifier
            bundle_order: Bundle order in document
            original_fields: Original field contents
            converted_content: Converted markdown content
            images_info: Optional image position info

        Returns:
            BundleQualityReport
        """
        logger.info(f"Checking bundle: {bundle_id}")

        # Build prompt
        messages = build_bundle_check_prompt(
            bundle_id=bundle_id,
            original_fields=original_fields,
            converted_content=converted_content,
            images_info=images_info,
        )

        # Call LLM
        try:
            response = self.client.chat_json(
                messages=messages,
                temperature=self.config.temperature,
            )
        except LMStudioError as e:
            logger.error(f"LLM call failed for {bundle_id}: {e}")
            # Return empty report on error
            return BundleQualityReport(
                bundle_id=bundle_id,
                bundle_order=bundle_order,
            )

        # Parse result
        report = parse_issues_from_llm(
            bundle_id=bundle_id,
            llm_result=response,
            original_fields=original_fields,
            converted_content=converted_content,
        )
        report.bundle_order = bundle_order

        if report.has_issues:
            logger.info(
                f"Found {report.total_issues} issues in {bundle_id} "
                f"(high={report.high_count}, medium={report.medium_count}, low={report.low_count})"
            )
        else:
            logger.debug(f"No issues found in {bundle_id}")

        return report

    def check_bundles(
        self,
        bundles: List[Dict[str, Any]],
        converted_md: str,
        images_info: Optional[Dict[str, List[Dict]]] = None,
    ) -> List[BundleQualityReport]:
        """Check multiple bundles.

        Args:
            bundles: List of bundle data {id, order, fields}
            converted_content: Full converted markdown
            images_info: Optional {bundle_id: [images]}

        Returns:
            List of BundleQualityReport
        """
        reports = []

        for bundle in bundles:
            bundle_id = bundle["id"]
            bundle_order = bundle.get("order", 0)
            fields = bundle.get("fields", {})

            # Get images for this bundle if available
            bundle_images = None
            if images_info and bundle_id in images_info:
                bundle_images = images_info[bundle_id]

            # Extract content for this bundle from converted markdown
            # This is a simplified version - in real implementation,
            # you'd need to extract the specific bundle content
            bundle_content = converted_md  # For now, pass full content

            report = self.check_bundle(
                bundle_id=bundle_id,
                bundle_order=bundle_order,
                original_fields=fields,
                converted_content=bundle_content,
                images_info=bundle_images,
            )
            reports.append(report)

        return reports


def create_quality_agent(
    config: Optional[QualityCheckConfig] = None,
) -> QualityAgent:
    """Create a quality agent with the given config.

    Args:
        config: Optional configuration override

    Returns:
        QualityAgent instance
    """
    from .config import require_quality_check

    client = require_quality_check()
    return QualityAgent(client=client, config=config)
