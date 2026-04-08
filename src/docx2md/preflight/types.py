"""PDF Preflight Types.

Defines data structures for PDF preflight configuration via Marker.
"""

from dataclasses import dataclass, field


# Default Marker configuration
DEFAULT_TORCH_DEVICE = "cuda"
DEFAULT_WORKERS = 1

# Default OCR settings (shared with old ODL config)
DEFAULT_OUTPUT_FORMATS = ["markdown"]
DEFAULT_TIMEOUT = 300  # seconds
DEFAULT_OCR_LANGUAGE = "eng"
DEFAULT_OCR_DPI = 300


@dataclass
class PDFPreflightConfig:
    """Configuration for PDF preflight via Marker.

    Attributes:
        enabled: Whether PDF processing path is enabled.
            Defaults to False (DOCX path is primary).
        hybrid: Enable hybrid mode (OCR + text extraction).
            Defaults to False.
        ocr: Enable OCR-only mode (for scanned PDFs).
            Defaults to False.
        torch_device: Torch device for Marker (cuda/cpu/mps).
            Defaults to "cuda".
        workers: Number of worker processes for Marker.
            Defaults to 1 (6GB VRAM constraint).
        ocr_language: OCR language codes (e.g., "eng", "chi_sim+eng").
            Defaults to "eng".
        ocr_dpi: DPI for OCR processing.
            Defaults to 300.
        timeout: Timeout for Marker execution in seconds.
            Defaults to 300 (5 minutes).
    """

    # Core settings
    enabled: bool = False
    hybrid: bool = False
    ocr: bool = False

    # Marker settings
    torch_device: str = DEFAULT_TORCH_DEVICE
    workers: int = DEFAULT_WORKERS

    # OCR settings
    ocr_language: str = DEFAULT_OCR_LANGUAGE
    ocr_dpi: int = DEFAULT_OCR_DPI

    # Execution settings
    timeout: int = DEFAULT_TIMEOUT

    def is_enabled(self) -> bool:
        """Check if PDF preflight is enabled."""
        return self.enabled

    def has_ocr_enabled(self) -> bool:
        """Check if OCR is enabled (either standalone or hybrid)."""
        return self.ocr or self.hybrid

    @property
    def force_ocr(self) -> bool:
        """Convenience property matching old API."""
        return self.ocr


@dataclass
class JavaVersionInfo:
    """Stub for compatibility — Java is no longer used with Marker."""

    version: str = ""
    major: int = 0
    minor: int = 0
    patch: int = 0
    build: str = ""
    vendor: str = ""
    is_jre: bool = False
    path: str = ""

    def meets_minimum(self, min_version: int) -> bool:
        return self.major >= min_version


@dataclass
class MarkerVersionInfo:
    """Marker version information.

    Attributes:
        version: Marker version string (e.g. "1.0.0").
        path: Path to the marker command.
        has_gpu_support: Whether GPU support is detected.
    """

    version: str
    path: str
    has_gpu_support: bool = False

    def __str__(self) -> str:
        gpu = " + GPU" if self.has_gpu_support else ""
        return f"Marker {self.version}{gpu}"


# Schema version for compatibility
PDF_PREFLIGHT_SCHEMA_VERSION = "1.0.0"
