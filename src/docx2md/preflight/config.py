"""Configuration management for PDF Preflight.

Provides configuration loading from environment variables following
the pattern established in docx2md.llm.config.
"""

import logging
import os
from typing import Optional

from .types import (
    DEFAULT_TORCH_DEVICE,
    DEFAULT_WORKERS,
    DEFAULT_TIMEOUT,
    DEFAULT_OCR_LANGUAGE,
    DEFAULT_OCR_DPI,
    PDFPreflightConfig,
)

logger = logging.getLogger(__name__)

# Environment variable prefix
ENV_PREFIX = "DOCX2MD_PDF_"


def _env_bool(key: str, default: bool = False) -> bool:
    """Parse boolean from environment variable.

    Args:
        key: Environment variable name (without prefix)
        default: Default value if not set

    Returns:
        Boolean value
    """
    value = os.environ.get(f"{ENV_PREFIX}{key.upper()}")
    if value is None:
        return default
    return value.lower() in ("true", "1", "yes", "on")


def _env_int(key: str, default: int) -> int:
    """Parse integer from environment variable.

    Args:
        key: Environment variable name (without prefix)
        default: Default value if not set or invalid

    Returns:
        Integer value
    """
    value = os.environ.get(f"{ENV_PREFIX}{key.upper()}")
    if value is None:
        return default
    try:
        return int(value)
    except ValueError:
        logger.warning(
            f"Invalid integer value for {ENV_PREFIX}{key.upper()}: {value}. "
            f"Using default: {default}"
        )
        return default


def _env_str(key: str, default: str) -> str:
    """Parse string from environment variable.

    Args:
        key: Environment variable name (without prefix)
        default: Default value if not set

    Returns:
        String value
    """
    return os.environ.get(f"{ENV_PREFIX}{key.upper()}", default)


def load_pdf_preflight_config_from_env() -> PDFPreflightConfig:
    """Load PDF preflight configuration from environment variables.

    Environment variables:
        - DOCX2MD_PDF_ENABLED: Enable PDF processing path (true/false)
        - DOCX2MD_PDF_HYBRID: Enable hybrid mode OCR+text (true/false)
        - DOCX2MD_PDF_OCR: Enable OCR-only mode (true/false)
        - DOCX2MD_PDF_TORCH_DEVICE: Torch device (cuda/cpu/mps)
        - DOCX2MD_PDF_WORKERS: Number of workers (default 1)
        - DOCX2MD_PDF_TIMEOUT: Timeout for execution in seconds
        - DOCX2MD_PDF_FORCE_OCR: Force OCR (true/false)
        - DOCX2MD_PDF_OCR_LANGUAGE: OCR language codes
        - DOCX2MD_PDF_OCR_DPI: DPI for OCR processing

    Returns:
        PDFPreflightConfig instance
    """
    return PDFPreflightConfig(
        enabled=_env_bool("ENABLED", False),
        hybrid=_env_bool("HYBRID", False),
        ocr=_env_bool("OCR", False),
        torch_device=_env_str("TORCH_DEVICE", DEFAULT_TORCH_DEVICE),
        workers=_env_int("WORKERS", DEFAULT_WORKERS),
        timeout=_env_int("TIMEOUT", DEFAULT_TIMEOUT),
        ocr_language=_env_str("OCR_LANGUAGE", DEFAULT_OCR_LANGUAGE),
        ocr_dpi=_env_int("OCR_DPI", DEFAULT_OCR_DPI),
    )


def describe_pdf_mode(config: PDFPreflightConfig) -> str:
    """Describe the effective PDF processing mode for logging/result metadata."""
    if config.hybrid:
        return "hybrid"
    if config.ocr:
        return "ocr"
    return "deterministic"


# Global config instance
_pdf_preflight_config: Optional[PDFPreflightConfig] = None


def get_pdf_preflight_config() -> PDFPreflightConfig:
    """Get the PDF preflight configuration.

    Loads from environment variables with defaults.

    Returns:
        PDFPreflightConfig instance
    """
    global _pdf_preflight_config
    if _pdf_preflight_config is None:
        _pdf_preflight_config = load_pdf_preflight_config_from_env()
    return _pdf_preflight_config


def reset_preflight_config() -> None:
    """Reset the global PDF preflight configuration.

    This forces a reload from environment variables on next access.
    """
    global _pdf_preflight_config
    _pdf_preflight_config = None
