"""
Tests for auth.py - browser_login function.
All tests use mocked playwright - no live browser or network requests.
"""

from __future__ import annotations

import asyncio
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from mcp_is_muni.client import ISMuniClient


class MockPlaywrightModule:
    """Mock playwright module for testing."""
    def __init__(self):
        self.async_api = MagicMock()
        self.async_api.async_playwright = None
        self._impl = MagicMock()
        self._impl._errors = MagicMock()
        self._impl._errors.TargetClosedError = type("TargetClosedError", (Exception,), {})


def _install_playwright_mock(mock_playwright_obj=None):
    """Install a mock playwright module in sys.modules."""
    mock_module = MockPlaywrightModule()
    if mock_playwright_obj is not None:
        mock_module.async_api.async_playwright = mock_playwright_obj
    else:
        # Default: raise ImportError when called
        mock_module.async_api.async_playwright = MagicMock(side_effect=ImportError("No module named 'playwright'"))

    original_modules = {}
    for key in list(sys.modules.keys()):
        if key.startswith("playwright"):
            original_modules[key] = sys.modules[key]
            del sys.modules[key]

    sys.modules["playwright"] = mock_module
    sys.modules["playwright.async_api"] = mock_module.async_api
    sys.modules["playwright._impl"] = mock_module._impl
    sys.modules["playwright._impl._errors"] = mock_module._impl._errors

    return original_modules


def _restore_modules(original_modules):
    """Restore original modules."""
    for key in list(sys.modules.keys()):
        if key.startswith("playwright"):
            del sys.modules[key]
    sys.modules.update(original_modules)


class TestBrowserLogin:
    """Tests for the browser_login function."""

    @pytest.fixture
    def mock_client(self, isolate_config_dir) -> ISMuniClient:
        """Create a client with isolated config."""
        return ISMuniClient()

    def _make_mock_playwright(self):
        """Create a mock playwright async context manager."""
        mock_playwright = AsyncMock()
        mock_playwright.__aenter__ = AsyncMock(return_value=mock_playwright)
        mock_playwright.__aexit__ = AsyncMock(return_value=None)
        return mock_playwright

    def _make_mock_browser(self):
        """Create a mock browser object."""
        mock_browser = AsyncMock()
        mock_browser.close = AsyncMock()
        return mock_browser

    def _make_mock_context(self):
        """Create a mock context object."""
        mock_context = AsyncMock()
        mock_context.close = AsyncMock()
        mock_context.cookies = AsyncMock(return_value=[])
        return mock_context

    def _make_mock_page(self):
        """Create a mock page object."""
        mock_page = AsyncMock()
        mock_page.goto = AsyncMock()
        return mock_page

    @pytest.fixture(autouse=True)
    def _mock_playwright_module(self):
        """Auto-mock playwright module for all tests."""
        original = _install_playwright_mock()
        yield
        _restore_modules(original)

    @pytest.mark.asyncio
    async def test_browser_login_playwright_not_installed(self, mock_client):
        """Test browser_login when playwright is not installed."""
        from mcp_is_muni.auth import browser_login

        # Simulate playwright not installed
        with patch.dict(sys.modules, {"playwright": None, "playwright.async_api": None}):
            result = await browser_login(mock_client)
        assert result is False

    @pytest.mark.asyncio
    async def test_browser_login_launch_fails_all_channels(self, mock_client):
        """Test browser_login when all browser launch attempts fail."""
        from mcp_is_muni.auth import browser_login

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.side_effect = Exception("Launch failed")
        mock_playwright.chromium = mock_chromium
        mock_firefox = AsyncMock()
        mock_firefox.launch.side_effect = Exception("Firefox launch failed")
        mock_playwright.firefox = mock_firefox

        # Update the mock module
        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        result = await browser_login(mock_client)
        assert result is False

    @pytest.mark.asyncio
    async def test_browser_login_new_context_raises_target_closed_error(self, mock_client):
        """Test browser_login when new_context() raises TargetClosedError."""
        from mcp_is_muni.auth import browser_login

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.side_effect = Exception("Target closed")

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium
        mock_playwright.firefox = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        result = await browser_login(mock_client)
        assert result is False
        assert mock_browser.close.call_count >= 1

    @pytest.mark.asyncio
    async def test_browser_login_new_context_raises_generic_exception(self, mock_client):
        """Test browser_login when new_context() raises a generic exception."""
        from mcp_is_muni.auth import browser_login

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.side_effect = Exception("Context creation failed")

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium
        mock_playwright.firefox = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        result = await browser_login(mock_client)
        assert result is False
        assert mock_browser.close.call_count >= 1

    @pytest.mark.asyncio
    async def test_browser_login_new_page_raises_exception(self, mock_client):
        """Test browser_login when new_page() raises an exception."""
        from mcp_is_muni.auth import browser_login

        mock_context = self._make_mock_context()
        mock_context.new_page.side_effect = Exception("Page creation failed")

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.return_value = mock_context

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium
        mock_playwright.firefox = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        result = await browser_login(mock_client)
        assert result is False
        assert mock_browser.close.call_count >= 1

    @pytest.mark.asyncio
    async def test_browser_login_goto_raises_timeout_error(self, mock_client):
        """Test browser_login when page.goto() raises TimeoutError."""
        from mcp_is_muni.auth import browser_login

        mock_page = self._make_mock_page()
        mock_page.goto.side_effect = TimeoutError("Navigation timeout")

        mock_context = self._make_mock_context()
        mock_context.new_page.return_value = mock_page

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.return_value = mock_context

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium
        mock_playwright.firefox = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        result = await browser_login(mock_client)
        assert result is False
        assert mock_browser.close.call_count >= 1

    @pytest.mark.asyncio
    async def test_browser_login_context_cookies_raises_target_closed_error(self, mock_client):
        """Test browser_login when context.cookies() raises TargetClosedError during wait loop."""
        from mcp_is_muni.auth import browser_login

        mock_page = self._make_mock_page()

        mock_context = self._make_mock_context()
        mock_context.new_page.return_value = mock_page
        mock_context.cookies = AsyncMock(side_effect=[[{"name": "other", "value": "val"}], Exception("Target closed")])

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.return_value = mock_context

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        with patch("asyncio.sleep", new_callable=AsyncMock):
            result = await browser_login(mock_client)
            assert result is False
            mock_browser.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_browser_login_success(self, mock_client):
        """Test successful browser_login flow."""
        from mcp_is_muni.auth import browser_login

        mock_page = self._make_mock_page()

        mock_context = self._make_mock_context()
        mock_context.new_page.return_value = mock_page
        mock_context.cookies = AsyncMock(return_value=[
            {"name": "__Host-issession", "value": "session123"},
            {"name": "__Host-iscreds", "value": "creds456"},
        ])

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.return_value = mock_context

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        with patch("mcp_is_muni.client.ISMuniClient.check_auth_status", new_callable=AsyncMock) as mock_check:
            mock_check.return_value = {
                "authenticated": True,
                "student_name": "Test Student",
                "uco": "123456",
                "current_semester": "Autumn 2024",
                "url": "https://is.muni.cz/auth/student/?lang=en",
            }
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await browser_login(mock_client)
                assert result is True
                mock_browser.close.assert_called_once()
                mock_context.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_browser_login_firefox_fallback(self, mock_client):
        """Test browser_login falls back to firefox when chromium channels fail."""
        from mcp_is_muni.auth import browser_login

        # Chromium fails, firefox succeeds
        chromium_browser = AsyncMock()
        chromium_browser.launch.side_effect = Exception("Chromium not available")

        firefox_browser = self._make_mock_browser()
        firefox_browser.launch = AsyncMock(return_value=firefox_browser)

        mock_context = self._make_mock_context()
        mock_context.new_page = AsyncMock(return_value=self._make_mock_page())
        mock_context.cookies = AsyncMock(return_value=[
            {"name": "__Host-issession", "value": "session123"},
        ])
        firefox_browser.new_context = AsyncMock(return_value=mock_context)

        mock_playwright = self._make_mock_playwright()
        mock_playwright.chromium = chromium_browser
        mock_playwright.firefox = firefox_browser

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        with patch("mcp_is_muni.client.ISMuniClient.check_auth_status", new_callable=AsyncMock) as mock_check:
            mock_check.return_value = {
                "authenticated": True,
                "student_name": "Test Student",
                "uco": "123456",
                "current_semester": "Autumn 2024",
                "url": "https://is.muni.cz/auth/student/?lang=en",
            }
            with patch("asyncio.sleep", new_callable=AsyncMock):
                result = await browser_login(mock_client)
                assert result is True
                firefox_browser.launch.assert_called_once()
                firefox_browser.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_browser_login_cancelled_error(self, mock_client):
        """Test browser_login handles asyncio.CancelledError during wait loop."""
        from mcp_is_muni.auth import browser_login

        mock_page = self._make_mock_page()

        mock_context = self._make_mock_context()
        mock_context.new_page.return_value = mock_page

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.return_value = mock_context

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        with patch("asyncio.sleep", side_effect=asyncio.CancelledError()):
            result = await browser_login(mock_client)
            assert result is False
            mock_browser.close.assert_called_once()

    @pytest.mark.asyncio
    async def test_browser_login_close_suppresses_exception(self, mock_client):
        """Test that browser.close() exceptions are suppressed in finally block."""
        from mcp_is_muni.auth import browser_login

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.side_effect = Exception("Context failed")
        mock_browser.close.side_effect = Exception("Close failed")

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium
        mock_playwright.firefox = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        # Should not raise despite close() failing
        result = await browser_login(mock_client)
        assert result is False
        assert mock_browser.close.call_count >= 1

    @pytest.mark.asyncio
    async def test_browser_login_context_close_suppresses_exception(self, mock_client):
        """Test that context.close() exceptions are suppressed."""
        from mcp_is_muni.auth import browser_login

        mock_context = self._make_mock_context()
        mock_context.new_page.side_effect = Exception("Page failed")
        mock_context.close.side_effect = Exception("Context close failed")

        mock_browser = self._make_mock_browser()
        mock_browser.new_context.return_value = mock_context

        mock_playwright = self._make_mock_playwright()
        mock_chromium = AsyncMock()
        mock_chromium.launch.return_value = mock_browser
        mock_playwright.chromium = mock_chromium
        mock_playwright.firefox = mock_chromium

        sys.modules["playwright"].async_api.async_playwright = lambda: mock_playwright

        # Should not raise despite context.close() failing
        result = await browser_login(mock_client)
        assert result is False
        assert mock_browser.close.call_count >= 1
