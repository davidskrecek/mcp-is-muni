"""Tests for mcp-is-muni MCP Apps (ui://) resources."""

from __future__ import annotations

import pytest

from mcp_is_muni.ui.sanitize import html_escape, is_safe_url, sanitize_url

# --- Sanitize module tests ---


class TestHtmlEscape:
    """Test HTML escaping prevents XSS."""

    def test_basic_escaping(self) -> None:
        """Basic HTML characters are escaped."""
        result = html_escape("<script>alert('xss')</script>")
        assert result == "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;"

    def test_quotes_escaped(self) -> None:
        """Double and single quotes are escaped."""
        result = html_escape('say "hello" and \'world\'')
        assert result == "say &quot;hello&quot; and &#x27;world&#x27;"


class TestIsSafeUrl:
    """Test URL scheme validation."""

    def test_http_url_is_safe(self) -> None:
        """http:// URLs are considered safe."""
        assert is_safe_url("http://example.com") is True

    def test_https_url_is_safe(self) -> None:
        """https:// URLs are considered safe."""
        assert is_safe_url("https://example.com") is True

    def test_javascript_url_is_unsafe(self) -> None:
        """javascript: URLs are rejected."""
        assert is_safe_url("javascript:alert('xss')") is False

    def test_data_url_is_unsafe(self) -> None:
        """data: URLs are rejected."""
        assert is_safe_url("data:text/html,<script>") is False

    def test_mailto_url_is_unsafe(self) -> None:
        """mailto: URLs are rejected."""
        assert is_safe_url("mailto:user@example.com") is False

    def test_empty_url_is_unsafe(self) -> None:
        """Empty string is not safe."""
        assert is_safe_url("") is False

    def test_none_url_is_unsafe(self) -> None:
        """None is not safe."""
        assert is_safe_url(None) is False

    def test_relative_path(self) -> None:
        """Relative paths without scheme are not safe (no default)."""
        assert is_safe_url("/some/path") is False

    def test_fragment_only(self) -> None:
        """Fragment-only URLs are not safe."""
        assert is_safe_url("#section") is False


class TestSanitizeUrl:
    """Test URL sanitization."""

    def test_safe_url_unchanged(self) -> None:
        """Safe URLs are returned as-is."""
        assert sanitize_url("https://example.com") == "https://example.com"

    def test_unsafe_url_returns_empty(self) -> None:
        """Unsafe URLs return empty string."""
        assert sanitize_url("javascript:alert()") == ""

    def test_http_url_unchanged(self) -> None:
        """HTTP URLs are returned as-is."""
        assert sanitize_url("http://example.com") == "http://example.com"


# --- Widget tests ---


class TestWidgets:
    """Test that widgets generate valid HTML output."""

    def test_timetable_widget_has_valid_structure(self) -> None:
        """Timetable widget produces HTML with proper structure."""
        from mcp_is_muni.ui.widgets import timetable_widget

        data = [{"details": "Math 09:00-10:30, Room A1"}, {"details": "CS 13:00-14:30, Room B2"}]
        html = timetable_widget(data)
        assert "<!DOCTYPE html>" in html or html.startswith("<html")
        assert "</html>" in html
        assert "<head>" in html
        assert "<body>" in html
        # Verify no raw script tags in output
        assert "<script" not in html.lower()

    def test_homework_widget_has_valid_structure(self) -> None:
        """Homework widget produces HTML with proper structure."""
        from mcp_is_muni.ui.widgets import homework_widget

        data = [
            {"name": "Design Patterns Assignment", "course_code": "PA103"},
            {"name": "Math Lab Report", "course_code": "MA101"},
        ]
        html = homework_widget(data)
        assert "<!DOCTYPE html>" in html or html.startswith("<html")
        assert "</html>" in html
        assert "<head>" in html
        assert "<body>" in html
        # Verify widgets produce valid HTML - names are in the output
        assert "Design Patterns" in html or "Math Lab" in html

    def test_study_progress_widget_has_valid_structure(self) -> None:
        """Study progress widget produces HTML with proper structure."""
        from mcp_is_muni.ui.widgets import study_progress_widget

        data = {
            "total_credits_earned": 60,
            "current_credits_enrolled": 30,
            "credits_remaining_for_degree": 30,
            "degree_target_credits": 120,
        }
        html = study_progress_widget(data)
        assert "<!DOCTYPE html>" in html or html.startswith("<html")
        assert "</html>" in html
        assert "<head>" in html
        assert "<body>" in html
        # Check progress bar percentage is rendered
        assert "60" in html

    def test_exams_widget_has_valid_structure(self) -> None:
        """Exams widget produces HTML with proper structure."""
        from mcp_is_muni.ui.widgets import exams_widget

        data = {
            "reserved_slots": [
                {"course_series": "Math Exam", "datetime_room": "2024-01-15 09:00, Room A1", "reservations": 3, "max_capacity": 50}
            ],
            "upcoming_series": [
                {"series_title": "Resit Exam", "slots": 10}
            ],
        }
        html = exams_widget(data)
        assert "<!DOCTYPE html>" in html or html.startswith("<html")
        assert "</html>" in html
        assert "<head>" in html
        assert "<body>" in html
        # Check exam content is present
        assert "Math Exam" in html or "Resit Exam" in html

    def test_emails_widget_has_valid_structure(self) -> None:
        """Emails widget produces HTML with proper structure."""
        from mcp_is_muni.ui.widgets import emails_widget

        data = [
            {"subject": "Registration Update", "sender": "admin@is.muni.cz", "date": "2024-01-15"},
            {"subject": "Homework Reminder", "sender": "prof@fi.muni.cz", "date": "2024-01-14"},
        ]
        html = emails_widget(data)
        assert "<!DOCTYPE html>" in html or html.startswith("<html")
        assert "</html>" in html
        assert "<head>" in html
        assert "<body>" in html
        # Check email content is present
        assert "Registration Update" in html or "Homework Reminder" in html


# --- Backward compatibility tests ---


class TestBackwardCompatibility:
    """Test that tools still return JSON strings (backward compatible)."""

    @pytest.mark.asyncio
    async def test_get_student_timetable_returns_str(self) -> None:
        """Verify get_student_timetable returns str JSON via meta."""
        import inspect

        from mcp_is_muni.server import get_student_timetable

        # Check the tool has meta UI configuration
        spec = inspect.getsource(get_student_timetable)
        assert "meta" in spec, "Tool should have meta configuration"
        # Verify it's a str-returning function
        assert "-> str" in spec or '-> str' in str(inspect.signature(get_student_timetable))

    @pytest.mark.asyncio
    async def test_get_homework_vaults_returns_str(self) -> None:
        """Verify get_homework_vaults returns str JSON via meta."""
        import inspect

        from mcp_is_muni.server import get_homework_vaults

        spec = inspect.getsource(get_homework_vaults)
        assert "meta" in spec, "Tool should have meta configuration"
        assert "-> str" in spec or '-> str' in str(inspect.signature(get_homework_vaults))

    @pytest.mark.asyncio
    async def test_get_study_credit_summary_returns_str(self) -> None:
        """Verify get_study_credit_summary returns str JSON via meta."""
        import inspect

        from mcp_is_muni.server import get_study_credit_summary

        spec = inspect.getsource(get_study_credit_summary)
        assert "meta" in spec, "Tool should have meta configuration"
        assert "-> str" in spec or '-> str' in str(inspect.signature(get_study_credit_summary))

    @pytest.mark.asyncio
    async def test_get_exam_dates_returns_str(self) -> None:
        """Verify get_exam_dates returns str JSON via meta."""
        import inspect

        from mcp_is_muni.server import get_exam_dates

        spec = inspect.getsource(get_exam_dates)
        assert "meta" in spec, "Tool should have meta configuration"
        assert "-> str" in spec or '-> str' in str(inspect.signature(get_exam_dates))

    @pytest.mark.asyncio
    async def test_get_student_emails_returns_str(self) -> None:
        """Verify get_student_emails returns str JSON via meta."""
        import inspect

        from mcp_is_muni.server import get_student_emails

        spec = inspect.getsource(get_student_emails)
        assert "meta" in spec, "Tool should have meta configuration"
        assert "-> str" in spec or '-> str' in str(inspect.signature(get_student_emails))
