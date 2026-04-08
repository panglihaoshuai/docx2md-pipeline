"""Shared normalized artifact contract for DOCX/PDF downstream stages.

This module defines the minimal shape expected by current downstream logic,
based on:
- `docx2md.extraction.allocator`
- `docx2md.extraction.s2_materialize`
- `docx2md.restoration.s3_restore`

Current downstream stages require only:
- engine identifier
- converted markdown path
- block entries keyed by `block_id`
- manifest rows keyed by `block_id` with placeholder tokens and restore strategy
- source metadata

Image/table coordinates and bounding boxes are intentionally optional metadata.
They are available for future PDF normalization but are not required by
existing restore/gate behavior.
"""

from typing import Literal, TypedDict

BlockType = Literal["image", "table", "other_risky"]
RestoreStrategy = Literal[
    "markdown_table",
    "html_table",
    "exported_image",
    "image_embed",
    "review_only",
]
SourceType = Literal["docx", "pdf"]


class BoundingBox(TypedDict):
    """Optional geometric metadata for layout-aware sources (e.g. PDF)."""

    page_index: int
    x0: float
    y0: float
    x1: float
    y1: float


class BlockLayoutMetadata(TypedDict, total=False):
    """Optional per-block layout metadata.

    This is non-binding metadata; downstream restore logic must not depend on it.
    """

    bbox: BoundingBox
    source_unit: str
    confidence: float


class NormalizedBlockRequired(TypedDict):
    """Minimum block shape required by current downstream restore logic."""

    block_id: str
    block_type: BlockType
    structural_summary: str


class NormalizedBlock(NormalizedBlockRequired, total=False):
    """Compatible superset of current S2 block fields.

    Extra fields are optional to keep the contract minimal while remaining
    compatible with existing DOCX-first outputs.
    """

    bundle_id: str
    field_label: str
    ownership_role: str
    source_paragraph_index: int
    source_order_hint: int
    pre_context: str
    post_context: str
    content_hash: str
    restore_strategy: RestoreStrategy


class ManifestRowRequired(TypedDict):
    """Minimum manifest row shape consumed by restoration/integrity stages."""

    block_id: str
    start_token: str
    end_token: str
    payload_ref: str | None
    resolved_restore_strategy: RestoreStrategy


class ManifestRow(ManifestRowRequired, total=False):
    status: str


class AssetRecord(TypedDict, total=False):
    """Normalized asset reference for image/table payloads."""

    block_id: str
    path: str
    media_type: str


class AssetCollections(TypedDict, total=False):
    """Optional grouped payload assets by type."""

    images: list[AssetRecord]
    tables: list[AssetRecord]


class ArtifactMetadataRequired(TypedDict):
    source_type: SourceType
    source_fingerprint: str


class ArtifactMetadata(ArtifactMetadataRequired, total=False):
    """Metadata shared across normalized artifacts.

    `layout_by_block_id` is optional and intended for PDF extraction metadata.
    """

    layout_by_block_id: dict[str, BlockLayoutMetadata]


class NormalizedArtifactRequired(TypedDict):
    """Top-level normalized artifact contract."""

    engine: str
    converted_markdown_path: str
    blocks: list[NormalizedBlock]
    manifest_rows: list[ManifestRow]
    metadata: ArtifactMetadata


class NormalizedArtifact(NormalizedArtifactRequired, total=False):
    assets: AssetCollections


MINIMUM_BLOCK_KEYS = ("block_id", "block_type", "structural_summary")
MINIMUM_MANIFEST_ROW_KEYS = (
    "block_id",
    "start_token",
    "end_token",
    "payload_ref",
    "resolved_restore_strategy",
)


__all__ = [
    "ArtifactMetadata",
    "ArtifactMetadataRequired",
    "AssetCollections",
    "AssetRecord",
    "BlockLayoutMetadata",
    "BlockType",
    "BoundingBox",
    "MINIMUM_BLOCK_KEYS",
    "MINIMUM_MANIFEST_ROW_KEYS",
    "ManifestRow",
    "ManifestRowRequired",
    "NormalizedArtifact",
    "NormalizedArtifactRequired",
    "NormalizedBlock",
    "NormalizedBlockRequired",
    "RestoreStrategy",
    "SourceType",
]
