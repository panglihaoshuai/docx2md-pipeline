from pathlib import Path
from typing import Literal

from ..preflight import get_pdf_preflight_config


EngineName = Literal["docx", "pdf"]


def resolve_engine(doc_path: Path) -> EngineName:
    suffix = doc_path.suffix.lower()
    if suffix == ".docx":
        return "docx"
    if suffix == ".pdf":
        if not get_pdf_preflight_config().enabled:
            raise RuntimeError(
                "PDF processing is disabled. Set DOCX2MD_PDF_ENABLED=true to enable the PDF engine."
            )
        return "pdf"
    raise RuntimeError(f"Unsupported input suffix: {suffix or '<none>'}")
