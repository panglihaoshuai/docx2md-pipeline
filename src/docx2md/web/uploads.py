"""Upload helper utilities for web layer."""

SUPPORTED_SUFFIXES = frozenset({".docx", ".pdf"})


def is_supported_upload_suffix(filename: str) -> bool:
    """Check if the file suffix is supported for upload.

    Args:
        filename: The filename to check.

    Returns:
        True if the filename ends with a supported suffix (.docx or .pdf).
    """
    if not filename:
        return False
    suffix = filename.lower().rsplit(".", 1)[-1]
    return f".{suffix}" in SUPPORTED_SUFFIXES


def resolve_upload_engine(filename: str) -> str:
    """Determine the upload engine based on filename suffix.

    Args:
        filename: The filename to check.

    Returns:
        The engine name: "docx" or "pdf".

    Raises:
        RuntimeError: If the filename suffix is not supported.
    """
    suffix = filename.lower().rsplit(".", 1)[-1]
    if suffix == "docx":
        return "docx"
    if suffix == "pdf":
        return "pdf"
    raise RuntimeError(f"Unsupported upload suffix: .{suffix}")
