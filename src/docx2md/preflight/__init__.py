"""PDF Preflight Configuration and Availability Module.

Provides environment-driven configuration and availability checks
for Marker PDF integration.

This module is self-contained and does not perform actual PDF conversion.
"""

from .config import (
    describe_pdf_mode,
    get_pdf_preflight_config,
    load_pdf_preflight_config_from_env,
    reset_preflight_config,
)
from .availability import (
    MarkerAvailabilityError,
    PDFPreflightAvailability,
    check_marker_availability,
    is_pdf_preflight_available,
    require_pdf_preflight,
    get_pdf_preflight_availability_checker,
    # Backward compatibility aliases (Java-based functions removed)
    JavaAvailabilityError as _JavaError,
)

# Backward compatibility: keep old names as aliases
# These are deprecated and will be removed in a future version
check_java_availability = check_marker_availability
get_java_version = lambda *args, **kwargs: None  # type: ignore[assignment]
get_java_version_info = lambda *args, **kwargs: (None, "Java no longer used")  # type: ignore[assignment]
is_java_available = lambda *args, **kwargs: False  # type: ignore[assignment]

__all__ = [
    # Config
    "describe_pdf_mode",
    "get_pdf_preflight_config",
    "load_pdf_preflight_config_from_env",
    "reset_preflight_config",
    # Availability
    "MarkerAvailabilityError",
    "PDFPreflightAvailability",
    "check_marker_availability",
    "is_pdf_preflight_available",
    "require_pdf_preflight",
    "get_pdf_preflight_availability_checker",
    # Deprecated aliases (for backward compatibility)
    "JavaAvailabilityError",  # alias for MarkerAvailabilityError
    "check_java_availability",
    "get_java_version",
    "get_java_version_info",
    "is_java_available",
]
