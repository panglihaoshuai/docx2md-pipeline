"""LM Studio Client for Local LLM Inference.

Provides an OpenAI-compatible interface to connect to LM Studio
running local models like glm-4.6v-flash.
"""

import base64
import json
import logging
import time
from pathlib import Path
from typing import Optional, Any

import requests

from .types import QualityCheckConfig

logger = logging.getLogger(__name__)


class LMStudioError(Exception):
    """Base exception for LM Studio client errors."""

    pass


class LMStudioUnavailableError(LMStudioError):
    """Raised when LM Studio is not available."""

    pass


class LMStudioTimeoutError(LMStudioError):
    """Raised when LM Studio request times out."""

    pass


class LMStudioAPIError(LMStudioError):
    """Raised when LM Studio returns an API error."""

    def __init__(self, message: str, status_code: Optional[int] = None):
        super().__init__(message)
        self.status_code = status_code


class LMStudioClient:
    """Client for LM Studio local LLM inference.

    Provides an OpenAI-compatible interface to connect to LM Studio
    running at http://localhost:1234/v1.

    Args:
        config: QualityCheckConfig containing LM Studio settings
    """

    def __init__(self, config: Optional[QualityCheckConfig] = None):
        self.config = config or QualityCheckConfig()
        self._session = requests.Session()
        self._session.headers.update(
            {
                "Content-Type": "application/json",
            }
        )

    @property
    def base_url(self) -> str:
        """Get the base URL for LM Studio API."""
        return self.config.base_url.rstrip("/")

    @property
    def model(self) -> str:
        """Get the model name."""
        return self.config.model

    def is_available(self) -> bool:
        """Check if LM Studio is running and accessible.

        Returns:
            True if LM Studio is available, False otherwise
        """
        try:
            response = self._session.get(f"{self.base_url}/models", timeout=5)
            return response.status_code == 200
        except (requests.RequestException, requests.Timeout):
            return False

    def list_models(self) -> list[dict]:
        """List available models in LM Studio.

        Returns:
            List of model information dictionaries

        Raises:
            LMStudioUnavailableError: If LM Studio is not available
        """
        if not self.is_available():
            raise LMStudioUnavailableError(
                "LM Studio is not available. Please ensure it's running."
            )

        response = self._session.get(f"{self.base_url}/models", timeout=10)

        if response.status_code != 200:
            raise LMStudioAPIError(
                f"Failed to list models: {response.text}", response.status_code
            )

        data = response.json()
        return data.get("data", [])

    def _make_request(
        self,
        messages: list[dict],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[int] = None,
    ) -> dict:
        """Make a chat completion request to LM Studio.

        Args:
            messages: List of message dictionaries
            temperature: Override config temperature
            max_tokens: Override config max_tokens
            timeout: Override config timeout

        Returns:
            Response dictionary from LM Studio

        Raises:
            LMStudioUnavailableError: If LM Studio is not available
            LMStudioTimeoutError: If request times out
            LMStudioAPIError: If API returns an error
        """
        if not self.is_available():
            raise LMStudioUnavailableError(
                "LM Studio is not available. Please ensure it's running."
            )

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature or self.config.temperature,
            "max_tokens": max_tokens or self.config.max_tokens,
        }

        request_timeout = timeout or self.config.timeout

        try:
            response = self._session.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                timeout=request_timeout,
            )
        except requests.Timeout as e:
            raise LMStudioTimeoutError(
                f"Request timed out after {request_timeout} seconds"
            ) from e
        except requests.RequestException as e:
            raise LMStudioError(f"Request failed: {str(e)}") from e

        if response.status_code != 200:
            raise LMStudioAPIError(f"API error: {response.text}", response.status_code)

        return response.json()

    def chat(
        self,
        messages: list[dict],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Send a chat request to LM Studio.

        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Override config temperature
            max_tokens: Override config max_tokens

        Returns:
            Response content as string

        Raises:
            LMStudioUnavailableError: If LM Studio is not available
            LMStudioTimeoutError: If request times out
            LMStudioAPIError: If API returns an error
        """
        # Retry logic (max 2 attempts)
        max_retries = 2
        last_error = None

        for attempt in range(max_retries):
            try:
                result = self._make_request(
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )

                # Extract content from response
                choices = result.get("choices", [])
                if not choices:
                    raise LMStudioAPIError("No choices in response")

                return choices[0].get("message", {}).get("content", "")

            except (LMStudioTimeoutError, LMStudioAPIError) as e:
                last_error = e
                if attempt < max_retries - 1:
                    wait_time = 2**attempt  # Exponential backoff
                    logger.warning(
                        f"Attempt {attempt + 1} failed: {e}. "
                        f"Retrying in {wait_time}s..."
                    )
                    time.sleep(wait_time)
                else:
                    raise

        # Should not reach here, but just in case
        raise last_error or LMStudioError("Max retries exceeded")

    def chat_with_image(
        self,
        text: str,
        image_path: Path,
        system_prompt: str = "You are a professional educational document quality inspector.",
        temperature: Optional[float] = None,
    ) -> str:
        """Send a chat request with an image to a vision-capable model.

        This method is for models that support vision input (like glm-4.6v-flash).

        Args:
            text: Text prompt
            image_path: Path to the image file
            system_prompt: System prompt to use
            temperature: Override config temperature

        Returns:
            Response content as string

        Raises:
            LMStudioUnavailableError: If LM Studio is not available
            LMStudioTimeoutError: If request times out
            LMStudioAPIError: If API returns an error
        """
        # Encode image as base64
        try:
            image_base64 = base64.b64encode(image_path.read_bytes()).decode("utf-8")
        except IOError as e:
            raise LMStudioError(f"Failed to read image: {e}") from e

        # Build message with image
        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_base64}"},
                    },
                    {"type": "text", "text": text},
                ],
            },
        ]

        return self.chat(messages, temperature=temperature)

    def chat_with_images(
        self,
        text: str,
        image_paths: list[Path],
        system_prompt: str = "You are a professional educational document quality inspector.",
        temperature: Optional[float] = None,
    ) -> str:
        """Send a chat request with multiple images.

        Args:
            text: Text prompt
            image_paths: List of paths to image files
            system_prompt: System prompt to use
            temperature: Override config temperature

        Returns:
            Response content as string
        """
        # Build content list with all images
        content_list = []

        for image_path in image_paths:
            try:
                image_base64 = base64.b64encode(image_path.read_bytes()).decode("utf-8")
                content_list.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_base64}"},
                    }
                )
            except IOError as e:
                logger.warning(f"Failed to read image {image_path}: {e}")
                continue

        # Add text
        content_list.append({"type": "text", "text": text})

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": content_list},
        ]

        return self.chat(messages, temperature=temperature)

    def chat_json(
        self,
        messages: list[dict],
        temperature: float = 0.3,
    ) -> dict:
        """Send a chat request and parse response as JSON.

        Args:
            messages: List of message dicts
            temperature: Low temperature for deterministic output

        Returns:
            Parsed JSON response

        Raises:
            LMStudioError: If response is not valid JSON
        """
        response = self.chat(messages, temperature=temperature)

        try:
            # Try to extract JSON from response
            # Handle cases where model returns markdown code blocks
            response = response.strip()
            if response.startswith("```json"):
                response = response[7:]
            elif response.startswith("```"):
                response = response[3:]
            if response.endswith("```"):
                response = response[:-3]

            return json.loads(response.strip())
        except json.JSONDecodeError as e:
            raise LMStudioError(
                f"Failed to parse JSON response: {e}\nResponse: {response[:200]}"
            ) from e

    def close(self) -> None:
        """Close the session."""
        self._session.close()


# Default client instance
_default_client: Optional[LMStudioClient] = None


def get_client(config: Optional[QualityCheckConfig] = None) -> LMStudioClient:
    """Get or create the default LM Studio client.

    Args:
        config: Optional configuration override

    Returns:
        LMStudioClient instance
    """
    global _default_client
    if _default_client is None or config is not None:
        _default_client = LMStudioClient(config)
    return _default_client


def reset_client() -> None:
    """Reset the default client."""
    global _default_client
    if _default_client:
        _default_client.close()
    _default_client = None
