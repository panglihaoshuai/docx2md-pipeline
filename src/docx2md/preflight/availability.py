"""Marker Availability Checks for PDF Preflight.

Provides utilities for detecting Marker installation and GPU availability,
with user-friendly error messages for missing or incompatible setup.
"""

import logging
import importlib.metadata
import importlib.util
import shutil
import subprocess
import sys
from typing import Optional

from .config import get_pdf_preflight_config
from .types import MarkerVersionInfo, PDFPreflightConfig

logger = logging.getLogger(__name__)


class MarkerAvailabilityError(Exception):
    """Raised when Marker is not available or incompatible.

    This exception provides user-friendly messages with actionable guidance.
    """

    def __init__(self, message: str, hint: Optional[str] = None):
        super().__init__(message)
        self.hint = hint

    def get_user_message(self) -> str:
        msg = str(self)
        if self.hint:
            msg = f"{msg}\n\nHint: {self.hint}"
        return msg


# Backward compatibility alias — code that imports JavaAvailabilityError gets MarkerAvailabilityError
JavaAvailabilityError = MarkerAvailabilityError


# Error messages
MARKER_NOT_FOUND_MESSAGE = (
    "Marker is not installed or not found in PATH.\n"
    "Marker PDF processing requires the Marker tool to be installed."
)

MARKER_CHECK_FAILED = (
    "Failed to check Marker version: {error}\n"
    "Please ensure Marker is installed and accessible."
)

MARKER_GPU_NOT_AVAILABLE = (
    "Marker is installed but GPU/CUDA is not available.\n"
    "Marker works best with GPU acceleration. Without it, processing will be very slow."
)

MARKER_INSTALL_HINTS = {
    "windows": (
        "Install Marker: pip install marker-pdf\n"
        "Or see: https://github.com/VikParuchuri/marker\n"
        "For GPU support, ensure NVIDIA drivers and CUDA are installed."
    ),
    "macos": (
        "Install Marker: pip install marker-pdf\n"
        "Or see: https://github.com/VikParuchuri/marker\n"
        "Note: macOS typically uses CPU-only processing."
    ),
    "linux": (
        "Install Marker: pip install marker-pdf\n"
        "Or see: https://github.com/VikParuchuri/marker\n"
        "For GPU support, ensure NVIDIA drivers, CUDA, and torch with CUDA are installed."
    ),
}


def get_marker_install_hint() -> str:
    """Get platform-appropriate Marker installation hint.

    Returns:
        Installation hint for current platform
    """
    import platform

    system = platform.system().lower()
    return MARKER_INSTALL_HINTS.get(system, MARKER_INSTALL_HINTS["linux"])


def _find_marker_binary() -> Optional[str]:
    """Find Marker binary in PATH.

    Returns:
        Full path to marker command if found, None otherwise
    """
    # Try 'marker' first, then 'marker_single'
    for name in ("marker", "marker_single"):
        path = shutil.which(name)
        if path:
            return path
    return None


def get_marker_command_base() -> Optional[list[str]]:
    """Get the base command used to invoke Marker.

    Returns:
        Command prefix for subprocess.run, or None if Marker is unavailable.
    """
    marker_binary = _find_marker_binary()
    if marker_binary:
        return [marker_binary]

    if importlib.util.find_spec("marker.scripts.convert_single") is not None:
        return [
            sys.executable,
            "-c",
            (
                "import os, sys; "
                "cwd = os.getcwd(); "
                "sys.path = [p for p in sys.path if p not in ('', cwd)]; "
                "from marker.scripts.convert_single import convert_single_cli; "
                "convert_single_cli.main(args=sys.argv[1:], standalone_mode=False)"
            ),
        ]

    return None


def _get_marker_runtime_label(command_base: list[str]) -> str:
    if len(command_base) == 1:
        return command_base[0]
    return "python -c marker.scripts.convert_single"


def _get_marker_version(command_base: list[str]) -> Optional[MarkerVersionInfo]:
    """Get Marker version by executing --version.

    Args:
        command_base: Base command used to invoke Marker

    Returns:
        MarkerVersionInfo if successful, None otherwise
    """
    try:
        version_str = importlib.metadata.version("marker-pdf")
    except importlib.metadata.PackageNotFoundError:
        try:
            result = subprocess.run(
                [*command_base, "--help"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                return None
            version_str = "marker-pdf (version unavailable)"
        except (subprocess.TimeoutExpired, subprocess.SubprocessError, OSError) as e:
            logger.debug(
                "Failed to determine Marker version from %s: %s",
                _get_marker_runtime_label(command_base),
                e,
            )
            return None

    # Check GPU availability via torch
    has_gpu = _check_gpu_availability()

    return MarkerVersionInfo(
        version=version_str,
        path=_get_marker_runtime_label(command_base),
        has_gpu_support=has_gpu,
    )


def _check_gpu_availability() -> bool:
    """Check if GPU/CUDA is available for Marker.

    Returns:
        True if GPU is available, False otherwise
    """
    try:
        import torch

        return torch.cuda.is_available()
    except ImportError:
        return False


def check_marker_availability(
    config: Optional[PDFPreflightConfig] = None,
) -> tuple[bool, Optional[str], Optional[MarkerVersionInfo]]:
    """Check if Marker is available and GPU is accessible.

    Args:
        config: Optional configuration override

    Returns:
        Tuple of (is_available, error_message, MarkerVersionInfo)
        If available: (True, None, MarkerVersionInfo)
        If unavailable: (False, error_message, None)
    """
    if config is None:
        config = get_pdf_preflight_config()

    # Find marker binary
    command_base = get_marker_command_base()
    if not command_base:
        error_msg = MARKER_NOT_FOUND_MESSAGE
        return False, error_msg + "\n\n" + get_marker_install_hint(), None

    # Get version info
    version_info = _get_marker_version(command_base)
    if not version_info:
        error_msg = MARKER_CHECK_FAILED.format(
            error="Could not determine Marker version"
        )
        return False, error_msg + "\n\n" + get_marker_install_hint(), None

    # GPU check is informational only — marker can run on CPU
    if not version_info.has_gpu_support:
        logger.info(
            f"Marker available but GPU not detected. "
            f"Processing will use CPU (slower). "
            f"TORCH_DEVICE=cpu will be used."
        )

    return True, None, version_info


class PDFPreflightAvailability:
    """Manages PDF preflight availability and graceful degradation.

    Follows the pattern established by QualityCheckAvailability in llm.config.
    """

    def __init__(self, config: Optional[PDFPreflightConfig] = None):
        self.config = config or get_pdf_preflight_config()
        self._checked = False
        self._available = False
        self._version_info: Optional[MarkerVersionInfo] = None
        self._error_message: Optional[str] = None

    @property
    def is_enabled(self) -> bool:
        """Check if PDF preflight is enabled in config."""
        return self.config.is_enabled()

    @property
    def is_available(self) -> bool:
        """Check if PDF preflight is available (cached)."""
        if not self.is_enabled:
            return False

        if not self._checked:
            self.check_availability()

        return self._available

    @property
    def version_info(self) -> Optional[MarkerVersionInfo]:
        """Get Marker version info if available."""
        return self._version_info

    @property
    def error_message(self) -> Optional[str]:
        """Get error message if not available."""
        return self._error_message

    def check_availability(self) -> bool:
        """Check if PDF preflight is available.

        This performs actual checks against Marker installation and GPU.

        Returns:
            True if available, False otherwise
        """
        if not self.is_enabled:
            logger.debug("PDF preflight is disabled in configuration")
            self._available = False
            self._checked = True
            return False

        available, error_msg, version_info = check_marker_availability(self.config)
        self._available = available
        self._version_info = version_info
        self._error_message = error_msg

        if available:
            ocr_status = (
                "with OCR enabled" if self.config.has_ocr_enabled() else "without OCR"
            )
            # version_info is guaranteed non-None when available is True
            gpu_status = (
                "GPU"
                if self._version_info and self._version_info.has_gpu_support
                else "CPU"
            )
            logger.info(
                f"PDF preflight ready. Marker: {version_info} ({gpu_status}), {ocr_status}"
            )
        else:
            logger.warning(
                f"PDF preflight unavailable: {error_msg}. PDF processing will be skipped."
            )

        self._checked = True
        return available

    def get_user_message(self) -> str:
        """Get user-friendly message about availability.

        Returns:
            Formatted message for display
        """
        if self.is_available:
            msg = f"PDF preflight ready (Marker {self._version_info})"
            if self.config.has_ocr_enabled():
                msg += " with OCR enabled"
            return msg

        if not self.is_enabled:
            return "PDF preflight is disabled in configuration."

        return self._error_message or "PDF preflight is unavailable."

    def reset(self) -> None:
        """Reset the availability check (force re-check)."""
        self._checked = False
        self._available = False
        self._version_info = None
        self._error_message = None


# Global availability checker
_availability_checker: Optional[PDFPreflightAvailability] = None


def get_pdf_preflight_availability_checker(
    config: Optional[PDFPreflightConfig] = None,
) -> PDFPreflightAvailability:
    """Get the global PDF preflight availability checker.

    Args:
        config: Optional configuration override

    Returns:
        PDFPreflightAvailability instance
    """
    global _availability_checker
    if _availability_checker is None or config is not None:
        _availability_checker = PDFPreflightAvailability(config)
    return _availability_checker


def is_pdf_preflight_available() -> bool:
    """Quick check if PDF preflight is available.

    Returns:
        True if PDF preflight is available for use
    """
    checker = get_pdf_preflight_availability_checker()
    return checker.is_available


def require_pdf_preflight(
    config: Optional[PDFPreflightConfig] = None,
) -> PDFPreflightAvailability:
    """Get availability checker or raise if unavailable.

    Returns:
        PDFPreflightAvailability for preflight operations

    Raises:
        MarkerAvailabilityError: If not available
    """
    checker = get_pdf_preflight_availability_checker(config)

    if not checker.is_available:
        error_msg = checker.error_message or "PDF preflight is unavailable."
        hint = get_marker_install_hint()
        raise MarkerAvailabilityError(error_msg, hint=hint)

    return checker
