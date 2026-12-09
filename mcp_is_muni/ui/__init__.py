"""
UI support for mcp-is-muni - MCP Apps (ui://) resources.

Provides HTML sanitization and CSP-safe widget templates for rich interactive
UI while maintaining 100% backward compatibility for plain-text/JSON clients.
"""

from .sanitize import html_escape, is_safe_url
from .widgets import (
    emails_widget,
    exams_widget,
    homework_widget,
    study_progress_widget,
    timetable_widget,
)

__all__ = [
    "html_escape",
    "is_safe_url",
    "timetable_widget",
    "homework_widget",
    "study_progress_widget",
    "exams_widget",
    "emails_widget",
]
