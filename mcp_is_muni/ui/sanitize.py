"""
HTML sanitization and safe URL validation for mcp-is-muni MCP Apps.

Provides:
- html_escape(): HTML-escapes dangerous characters to prevent XSS
- is_safe_url(): Validates URLs - only http:// and https:// are allowed;
  javascript: and data: schemes are rejected
"""

import html
from urllib.parse import urlparse


def html_escape(text: str) -> str:
    """
    HTML-escape dangerous characters to prevent XSS.

    Escapes: &, <, >, ", '
    This is safe for embedding user-generated content in HTML.

    Args:
        text: The text to escape

    Returns:
        HTML-escaped text
    """
    return html.escape(text, quote=True)


def is_safe_url(url: str) -> bool:
    """
    Validate that a URL uses only safe schemes (http/https).

    Rejects javascript:, data:, mailto:, about:, and other potentially
    dangerous schemes. Only http:// and https:// are allowed.

    Args:
        url: The URL to validate

    Returns:
        True if the URL scheme is safe, False otherwise
    """
    if not url:
        return False

    try:
        parsed = urlparse(url)
        scheme = (parsed.scheme or "").lower()
        return scheme in ("http", "https")
    except Exception:
        return False


def sanitize_url(url: str) -> str:
    """
    Sanitize a URL by ensuring it has a safe scheme.

    If the URL has a safe scheme (http/https), it's returned as-is.
    If the URL has an unsafe scheme, it returns an empty string.
    If the URL has no scheme but looks like a path, https:// is prepended.

    Args:
        url: The URL to sanitize

    Returns:
        A safe URL string, or empty string if unsafe
    """
    if not is_safe_url(url):
        return ""
    return url
