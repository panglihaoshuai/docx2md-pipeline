"""Content Fixer - AI-powered content repair for detected issues.

Provides functionality to:
- Auto-fix high/medium severity issues when possible
- Generate detailed fix suggestions for issues that cannot be auto-fixed
"""

import json
import logging
from dataclasses import dataclass
from typing import Optional, List, Dict, Any

from .client import LMStudioClient
from .types import (
    QualityIssue,
    IssueType,
    Severity,
    QualityCheckConfig,
)

logger = logging.getLogger(__name__)


FIX_PROMPT_TEMPLATE = """## 角色
你是一个专业的教育文档修复助手。根据质量检查报告的问题，修复转换后的 markdown 文档。

## 输入

### 原始 markdown（有问题）
```markdown
{markdown}
```

### 问题列表
{issues_json}

## 修复规则

1. **可自动修复**的问题（can_auto_fix: true）：
   - 直接应用修复建议
   - 保持其他内容不变

2. **无法自动修复**的问题（can_auto_fix: false）：
   - 给出详细的处理建议
   - 必须包含：
     - 具体的行号
     - 产生原因
     - 风险等级
     - 手动修复步骤

## 输出格式（JSON）
```json
{{
  "fixed_md": "修复后的完整 markdown",
  "auto_fixed": ["问题1", "问题2"],
  "manual_fix_required": [
    {{
      "issue": "问题描述",
      "location": "行号或位置",
      "cause": "产生原因",
      "risk": "high/medium/low",
      "fix_steps": ["步骤1", "步骤2"]
    }}
  ]
}}
```"""


SUGGESTION_PROMPT_TEMPLATE = """## 角色
你是一个专业的教育文档修复助手。分析以下问题并给出详细的修复建议。

## 问题
{issue_json}

## 上下文
- 原始内容: {original_content}
- 转换后内容: {converted_content}

## 要求
给出详细的修复建议，包括：
1. 具体位置（行号）
2. 产生原因
3. 风险等级
4. 修复步骤

## 输出格式（JSON）
```json
{{
  "location": "具体位置",
  "cause": "产生原因",
  "risk": "high/medium/low",
  "fix_steps": ["步骤1", "步骤2"],
  "suggested_fix": "建议的修复内容（如果有）"
}}
```"""


@dataclass
class FixResult:
    """Result of a fix operation."""

    success: bool
    fixed_markdown: Optional[str] = None
    auto_fixed: List[str] = None
    manual_fix_required: List[Dict[str, Any]] = None
    error: Optional[str] = None

    def __post_init__(self):
        if self.auto_fixed is None:
            self.auto_fixed = []
        if self.manual_fix_required is None:
            self.manual_fix_required = []


class ContentFixer:
    """AI-powered content fixer for quality issues."""

    def __init__(
        self,
        client: LMStudioClient,
        config: Optional[QualityCheckConfig] = None,
    ):
        self.client = client
        self.config = config or QualityCheckConfig()

    def fix_bundle(
        self,
        markdown: str,
        issues: List[QualityIssue],
    ) -> FixResult:
        """Fix issues in a bundle's markdown.

        Args:
            markdown: The markdown with issues
            issues: List of issues to fix

        Returns:
            FixResult with fixed markdown and/or manual fix suggestions
        """
        if not issues:
            return FixResult(
                success=True,
                fixed_markdown=markdown,
            )

        # Separate auto-fixable and manual issues
        auto_fixable = [i for i in issues if i.can_auto_fix]
        manual_only = [i for i in issues if not i.can_auto_fix]

        auto_fixed_descriptions = []
        manual_fixes = []

        # Auto-fix if enabled and there are auto-fixable issues
        if auto_fixable and self._should_auto_fix_any(auto_fixable):
            try:
                result = self._auto_fix(markdown, auto_fixable)
                if result.success:
                    markdown = result.fixed_markdown or markdown
                    auto_fixed_descriptions.extend(result.auto_fixed)
            except Exception as e:
                logger.error(f"Auto-fix failed: {e}")

        # Generate suggestions for manual fixes
        for issue in manual_only:
            suggestion = self._generate_suggestion(issue)
            if suggestion:
                manual_fixes.append(suggestion)

        return FixResult(
            success=True,
            fixed_markdown=markdown,
            auto_fixed=auto_fixed_descriptions,
            manual_fix_required=manual_fixes,
        )

    def _should_auto_fix_any(self, issues: List[QualityIssue]) -> bool:
        """Check if any issue should be auto-fixed based on config."""
        for issue in issues:
            if self.config.should_auto_fix(issue.severity):
                return True
        return False

    def _auto_fix(
        self,
        markdown: str,
        issues: List[QualityIssue],
    ) -> FixResult:
        """Attempt to auto-fix issues using LLM."""

        # Build issues JSON
        issues_json = json.dumps(
            [
                {
                    "issue_type": i.issue_type.value,
                    "location": i.location,
                    "description": i.description,
                    "fix_suggestion": i.fix_suggestion,
                }
                for i in issues
            ],
            ensure_ascii=False,
            indent=2,
        )

        # Build prompt
        prompt = FIX_PROMPT_TEMPLATE.format(
            markdown=markdown,
            issues_json=issues_json,
        )

        messages = [
            {"role": "system", "content": "你是一个专业的文档修复助手。"},
            {"role": "user", "content": prompt},
        ]

        # Call LLM
        response = self.client.chat_json(
            messages=messages,
            temperature=0.3,
        )

        # Parse response
        fixed_md = response.get("fixed_md", markdown)
        auto_fixed = response.get("auto_fixed", [])
        manual_required = response.get("manual_fix_required", [])

        return FixResult(
            success=True,
            fixed_markdown=fixed_md,
            auto_fixed=auto_fixed,
            manual_fix_required=manual_required,
        )

    def _generate_suggestion(self, issue: QualityIssue) -> Optional[Dict[str, Any]]:
        """Generate detailed fix suggestion for an issue."""

        # Build issue JSON
        issue_json = json.dumps(
            {
                "issue_type": issue.issue_type.value,
                "location": issue.location,
                "description": issue.description,
                "severity": issue.severity.value,
                "cause": issue.cause,
            },
            ensure_ascii=False,
            indent=2,
        )

        # Build prompt
        prompt = SUGGESTION_PROMPT_TEMPLATE.format(
            issue_json=issue_json,
            original_content=issue.original_content or "N/A",
            converted_content=issue.converted_content or "N/A",
        )

        messages = [
            {"role": "system", "content": "你是一个专业的文档修复助手。"},
            {"role": "user", "content": prompt},
        ]

        try:
            response = self.client.chat_json(
                messages=messages,
                temperature=0.3,
            )

            return {
                "issue_type": issue.issue_type.value,
                "location": response.get("location", issue.location),
                "cause": response.get("cause", issue.cause or "未知"),
                "risk": response.get("risk", issue.severity.value),
                "fix_steps": response.get("fix_steps", []),
                "suggested_fix": response.get("suggested_fix"),
            }

        except Exception as e:
            logger.error(f"Failed to generate suggestion: {e}")
            # Return basic info if LLM fails
            return {
                "issue_type": issue.issue_type.value,
                "location": issue.location,
                "cause": issue.cause or "未知",
                "risk": issue.severity.value,
                "fix_steps": ["需要人工检查"],
                "error": str(e),
            }


def create_content_fixer(
    config: Optional[QualityCheckConfig] = None,
) -> ContentFixer:
    """Create a content fixer.

    Args:
        config: Optional configuration

    Returns:
        ContentFixer instance
    """
    from .config import require_quality_check

    client = require_quality_check()
    return ContentFixer(client=client, config=config)
