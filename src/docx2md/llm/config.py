"""Configuration management for S5 Quality Check.

Provides configuration loading and graceful degradation utilities.
"""

import logging
import os
from typing import Optional

from .types import QualityCheckConfig
from .client import LMStudioClient, LMStudioUnavailableError

logger = logging.getLogger(__name__)


# Environment variable prefix
ENV_PREFIX = "DOCX2MD_LLM_"


def load_config_from_env() -> QualityCheckConfig:
    """Load configuration from environment variables.

    Environment variables:
        - DOCX2MD_LLM_BASE_URL: LM Studio base URL
        - DOCX2MD_LLM_MODEL: Model name
        - DOCX2MD_LLM_TEMPERATURE: Temperature for LLM calls
        - DOCX2MD_LLM_MAX_TOKENS: Max tokens for LLM calls
        - DOCX2MD_LLM_TIMEOUT: Timeout in seconds
        - DOCX2MD_LLM_AUTO_FIX_HIGH: Auto-fix high severity (true/false)
        - DOCX2MD_LLM_AUTO_FIX_MEDIUM: Auto-fix medium severity (true/false)
        - DOCX2MD_LLM_AUTO_FIX_LOW: Auto-fix low severity (true/false)
        - DOCX2MD_LLM_ENABLED: Enable quality checking (true/false)

    Returns:
        QualityCheckConfig instance
    """

    def _env_bool(key: str, default: bool = False) -> bool:
        value = os.environ.get(f"{ENV_PREFIX}{key.upper()}")
        if value is None:
            return default
        return value.lower() in ("true", "1", "yes", "on")

    def _env_int(key: str, default: int) -> int:
        value = os.environ.get(f"{ENV_PREFIX}{key.upper()}")
        if value is None:
            return default
        try:
            return int(value)
        except ValueError:
            return default

    def _env_float(key: str, default: float) -> float:
        value = os.environ.get(f"{ENV_PREFIX}{key.upper()}")
        if value is None:
            return default
        try:
            return float(value)
        except ValueError:
            return default

    return QualityCheckConfig(
        base_url=os.environ.get(f"{ENV_PREFIX}BASE_URL", "http://localhost:1234/v1"),
        model=os.environ.get(f"{ENV_PREFIX}MODEL", "glm-4.6v-flash"),
        temperature=_env_float("TEMPERATURE", 0.3),
        max_tokens=_env_int("MAX_TOKENS", 4096),
        timeout=_env_int("TIMEOUT", 30),
        check_every_bundle=_env_bool("ENABLED", True),
        auto_fix_high=_env_bool("AUTO_FIX_HIGH", True),
        auto_fix_medium=_env_bool("AUTO_FIX_MEDIUM", True),
        auto_fix_low=_env_bool("AUTO_FIX_LOW", False),
        check_image_position=_env_bool("CHECK_IMAGE_POSITION", True),
        check_content_integrity=_env_bool("CHECK_CONTENT_INTEGRITY", True),
        check_table_accuracy=_env_bool("CHECK_TABLE_ACCURACY", True),
    )


def get_quality_check_config() -> QualityCheckConfig:
    """Get the quality check configuration.

    Loads from environment variables with defaults.

    Returns:
        QualityCheckConfig instance
    """
    return load_config_from_env()


class QualityCheckAvailability:
    """Manages LM Studio availability and graceful degradation."""

    def __init__(self, config: Optional[QualityCheckConfig] = None):
        self.config = config or get_quality_check_config()
        self._client: Optional[LMStudioClient] = None
        self._checked = False
        self._available = False

    @property
    def is_enabled(self) -> bool:
        """Check if quality checking is enabled in config."""
        return self.config.is_enabled()

    @property
    def is_available(self) -> bool:
        """Check if LM Studio is available (cached)."""
        if not self.is_enabled:
            return False

        if not self._checked:
            self.check_availability()

        return self._available

    def check_availability(self) -> bool:
        """Check if LM Studio is available.

        This performs an actual check against the LM Studio server.

        Returns:
            True if available, False otherwise
        """
        if not self.is_enabled:
            logger.info("Quality checking is disabled in configuration")
            self._available = False
            self._checked = True
            return False

        try:
            client = self._get_client()
            self._available = client.is_available()

            if self._available:
                logger.info(f"LM Studio is available. Model: {self.config.model}")
            else:
                logger.warning(
                    "LM Studio is not available. Quality checking will be skipped."
                )

            self._checked = True
            return self._available

        except Exception as e:
            logger.warning(
                f"Failed to check LM Studio availability: {e}. "
                "Quality checking will be skipped."
            )
            self._available = False
            self._checked = True
            return False

    def _get_client(self) -> LMStudioClient:
        """Get or create LM Studio client."""
        if self._client is None:
            self._client = LMStudioClient(self.config)
        return self._client

    def get_client(self) -> Optional[LMStudioClient]:
        """Get LM Studio client if available.

        Returns:
            LMStudioClient if available, None otherwise
        """
        if self.is_available:
            return self._get_client()
        return None

    def get_client_or_raise(self) -> LMStudioClient:
        """Get LM Studio client or raise exception.

        Returns:
            LMStudioClient

        Raises:
            LMStudioUnavailableError: If LM Studio is not available
        """
        if not self.is_available:
            raise LMStudioUnavailableError(
                "LM Studio is not available. Cannot perform quality checking."
            )
        return self._get_client()

    def reset(self) -> None:
        """Reset the availability check (force re-check)."""
        self._checked = False
        self._available = False
        if self._client:
            self._client.close()
            self._client = None


# Global availability checker
_availability_checker: Optional[QualityCheckAvailability] = None


def get_availability_checker(
    config: Optional[QualityCheckConfig] = None,
) -> QualityCheckAvailability:
    """Get the global availability checker.

    Args:
        config: Optional configuration override

    Returns:
        QualityCheckAvailability instance
    """
    global _availability_checker
    if _availability_checker is None or config is not None:
        _availability_checker = QualityCheckAvailability(config)
    return _availability_checker


def reset_availability_checker() -> None:
    """Reset the global availability checker."""
    global _availability_checker
    if _availability_checker:
        _availability_checker.reset()
    _availability_checker = None


def is_quality_check_available() -> bool:
    """Quick check if quality checking is available.

    Returns:
        True if LM Studio is available for quality checking
    """
    checker = get_availability_checker()
    return checker.is_available


def require_quality_check() -> LMStudioClient:
    """Get quality check client or raise if unavailable.

    Returns:
        LMStudioClient for quality checking

    Raises:
        LMStudioUnavailableError: If not available
    """
    checker = get_availability_checker()
    return checker.get_client_or_raise()
