from dataclasses import dataclass, field
from typing import Literal, Optional
from enum import Enum

FieldLabel = Literal["题目类型", "难度等级", "题干", "选项", "参考答案", "过程解析"]

FIELD_ORDER: list[FieldLabel] = [
    "题目类型",
    "难度等级",
    "题干",
    "选项",
    "参考答案",
    "过程解析",
]


class FieldLabelEnum(Enum):
    TYPE = "题目类型"
    DIFFICULTY = "难度等级"
    STEM = "题干"
    OPTIONS = "选项"
    ANSWER = "参考答案"
    ANALYSIS = "过程解析"


@dataclass
class FieldContent:
    label: FieldLabel
    text: str
    paragraph_index: int
    field_order_index: int


@dataclass
class RawImageRef:
    image_id: str
    source_paragraph_index: int
    local_context_before: str
    local_context_after: str
    embedded: bool
    blip_id: Optional[str] = None


@dataclass
class SourceBlock:
    block_id: str
    block_type: Literal["image", "table", "other_risky"]
    paragraph_index: int
    content_hash: str


@dataclass
class ParseDefect:
    defect_code: str
    severity: Literal["fail", "hold"]
    description: str
    block_id: Optional[str] = None
    bundle_id: Optional[str] = None
    evidence: Optional[str] = None


@dataclass
class QuestionBundle:
    bundle_id: str
    order: int
    fields: dict[FieldLabel, FieldContent] = field(default_factory=dict)
    field_order_seen: list[FieldLabel] = field(default_factory=list)
    bundle_images: list[RawImageRef] = field(default_factory=list)
    start_paragraph_index: Optional[int] = None
    end_paragraph_index: Optional[int] = None


@dataclass
class ParseResult:
    bundles: list[QuestionBundle] = field(default_factory=list)
    defects: list[ParseDefect] = field(default_factory=list)
    total_paragraphs: int = 0
    source_fingerprint: str = ""
