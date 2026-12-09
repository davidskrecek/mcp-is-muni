"""
Exception hierarchy for IS MU client.
"""

from __future__ import annotations


class ISMuniError(Exception):
    """Base exception for all IS MU client errors."""

    def __init__(self, message: str, *, status_code: int | None = None, url: str | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.url = url

    def __str__(self) -> str:
        parts = [self.message]
        if self.status_code:
            parts.append(f"status={self.status_code}")
        if self.url:
            parts.append(f"url={self.url}")
        return " ".join(parts)


class ISMuniAuthError(ISMuniError):
    """Authentication/authorization failure (missing/invalid/expired cookies)."""


class ISMuniPermissionError(ISMuniError):
    """Permission denied for the requested resource (authenticated but insufficient rights)."""


class ISMuniNotFoundError(ISMuniError):
    """Requested resource not found (404)."""


class ISMuniRateLimitError(ISMuniError):
    """Rate limited by server (429)."""

    def __init__(
        self, message: str, *, retry_after: float | None = None, status_code: int | None = None, url: str | None = None
    ):
        super().__init__(message, status_code=status_code, url=url)
        self.retry_after = retry_after


class ISMuniNetworkError(ISMuniError):
    """Network/connection failure (DNS, timeout, SSL, etc.)."""


class ISMuniParseError(ISMuniError):
    """Failed to parse response (HTML/JSON structure changed)."""


class ISMuniValidationError(ISMuniError):
    """Invalid input parameters or configuration."""
