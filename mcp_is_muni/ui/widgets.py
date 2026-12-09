"""CSP-safe HTML/CSS/JS templates for mcp-is-muni MCP Apps widgets."""

from __future__ import annotations

from typing import Any

from .sanitize import html_escape


def timetable_widget(timetable_data: list[dict[str, Any]]) -> str:
    """Generate a CSP-safe HTML widget for student timetable."""
    rows = []
    for entry in timetable_data or []:
        if isinstance(entry, dict):
            details = entry.get("details", "") or entry.get("day", "") or ""
            if len(details) > 100:
                details = details[:97] + "..."
            rows.append(f"<tr><td>{html_escape(details)}</td></tr>")

    table_html = (
        "<table cellpadding='4' border='1' style='border-collapse: collapse; width: 100%;'>"
        + ("<thead><tr><th>Schedule</th></thead>" if rows else "")
        + "".join(rows)
        + "</table>"
        if rows
        else "<p>No timetable data available.</p>"
    )

    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/html">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Timetable - IS MU Student</title>
    <style>
        body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #333; }}
        h1 {{ color: #2d3748; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; }}
        table {{ margin-top: 1rem; }}
        td, th {{ padding: 0.5rem; vertical-align: top; }}
        .empty {{ color: #718096; font-style: italic; }}
    </style>
    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; img-src 'self' data:; style-src 'self'; script-nonce {{ nonce }}">
</head>
<body>
    <h1>Student Timetable</h1>
    {table_html}
    <p class="empty" style="display: {'>' not in table_html and 'No timetable' or 'none'}">No timetable data available.</p>
</body>
</html>"""


def homework_widget(vaults_data: list[dict[str, Any]]) -> str:
    """Generate a CSP-safe HTML widget for homework vaults."""
    items = []
    for vault in vaults_data or []:
        if isinstance(vault, dict):
            name = vault.get("name", vault.get("vault_url", "") or "")
            course = vault.get("course_code", vault.get("course", "") or "")
            if name:
                items.append(f"<li><strong>{html_escape(name)}</strong>"
                            + (f" ({html_escape(course)})" if course else "") + "</li>")

    list_html = (
        "<ul style='padding-left: 1.5rem;'>"
        + "".join(items)
        + "</ul>"
        if items
        else "<p>No homework vaults available.</p>"
    )

    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/html">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Homework Vaults - IS MU Student</title>
    <style>
        body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #333; }}
        h1 {{ color: #2d3748; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; }}
        ul {{ margin-top: 1rem; }}
        li {{ margin-bottom: 0.5rem; }}
        .empty {{ color: #718096; font-style: italic; }}
    </style>
    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; img-src 'self' data:; style-src 'self'; script-nonce {{ nonce }}">
</head>
<body>
    <h1>Homework Vaults</h1>
    {list_html}
    <p class="empty" style="display: {'>' not in list_html and 'No homework' or 'none'}">No homework vaults available.</p>
</body>
</html>"""


def study_progress_widget(credit_summary: dict[str, Any]) -> str:
    """Generate a CSP-safe HTML widget for study progress/credit summary."""
    earned = credit_summary.get("total_credits_earned", 0) or 0
    enrolled = credit_summary.get("current_credits_enrolled", 0) or 0
    remaining = credit_summary.get("credits_remaining_for_degree", 0) or 0
    target = credit_summary.get("degree_target_credits", 120) or 120

    progress_percent = int(earned / target * 100) if target > 0 else 0

    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/html">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Study Progress - IS MU Student</title>
    <style>
        body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #333; }}
        h1 {{ color: #2d3748; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; }}
        .progress-container {{ background: #e2e8f0; border-radius: 4px; height: 2rem; width: 100%; }}
        .progress-bar {{ height: 100%; width: {progress_percent}%; background: #48bb78; border-radius: 4px; transition: width 0.3s; }}
        .stats {{ display: flex; justify-content: space-between; margin-top: 1rem; font-size: 0.9rem; }}
        .stat-block {{ text-align: right; }}
    </style>
    <meta http-equiv="Content-Security-PPolicy" content="default-src 'self'; img-src 'self' data:; style-src 'self'; script-nonce {{ nonce }}">
</head>
<body>
    <h1>Study Progress</h1>
    <div class="progress-container">
        <div class="progress-bar"></div>
    </div>
    <div class="stats">
        <span>Earned: {earned} credits</span>
        <span>Enrolled: {enrolled} credits</span>
        <span>Remaining: {remaining} credits</span>
    </div>
    <p style="margin-top: 1rem; color: #718096; font-size: 0.9rem;">
        {earned} of {target} credits completed ({progress_percent}%)
    </p>
</body>
</html>"""


def exams_widget(exam_data: dict[str, Any]) -> str:
    """Generate a CSP-safe HTML widget for examination dates."""
    reserved = exam_data.get("reserved_slots", []) or []
    upcoming = exam_data.get("upcoming_series", []) or []

    reserved_rows = []
    for slot in reserved[:10]:
        if isinstance(slot, dict):
            course = slot.get("course_series", "") or ""
            datetime_room = slot.get("datetime_room", "") or ""
            reservations = slot.get("reservations", slot.get("reservations", 0)) or 0
            max_cap = slot.get("max_capacity", 0) or 0
            reserved_rows.append(
                f"<tr><td>{html_escape(course)}</td>"
                + f"<td>{html_escape(datetime_room)}</td>"
                + f"<td>{reservations}/{max_cap}</td></tr>"
            )

    upcoming_rows = []
    for series in upcoming[:5]:
        if isinstance(series, dict):
            title = series.get("series_title", "") or ""
            slots_data = series.get("slots", []) or 0
            slots_count = len(slots_data) if isinstance(slots_data, list) else (slots_data if isinstance(slots_data, int) else 0)
            upcoming_rows.append(
                f"<tr><td>{html_escape(title)}</td>"
                + f"<td>{slots_count} slots</td></tr>"
            )

    table_html = (
        "<h2>Reserved Slots</h2>"
        + "<table cellpadding='4' border='1' style='border-collapse: collapse; width: 100%;'>"
        + "<thead><tr><th>Course</th><th>Date/Room</th><th>Reservations</th></thead>"
        + "".join(reserved_rows)
        + "</table>"
        if reserved_rows
        else "<p>No reserved slots.</p>"
    )

    table_html += (
        "<h2>Upcoming Series</h2>"
        + "<table cellpadding='4' border='1' style='border-collapse: collapse; width: 100%;'>"
        + "<thead><tr><th>Series</th><th>Slots</th></thead>"
        + "".join(upcoming_rows)
        + "</table>"
        if upcoming_rows
        else "<p>No upcoming series.</p>"
    )

    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/html">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Examination Dates - IS MU Student</title>
    <style>
        body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #333; }}
        h1 {{ color: #2d3748; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; }}
        h2 {{ color: #48bb78; margin-top: 2rem; }}
        table {{ margin-top: 1rem; border-collapse: collapse; width: 100%; }}
        td, th {{ padding: 0.5rem; vertical-align: top; border: 1px solid #cbd5e0; }}
        .empty {{ color: #718096; font-style: italic; }}
    </style>
    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; img-src 'self' data:; style-src 'self'; script-nonce {{ nonce }}">
</head>
<body>
    <h1>Examination Dates</h1>
    {table_html}
</body>
</html>"""


def emails_widget(emails_data: list[dict[str, Any]]) -> str:
    """Generate a CSP-safe HTML widget for student emails."""
    items = []
    for email in emails_data or [][:20]:
        if isinstance(email, dict):
            subject = email.get("subject", "") or ""
            sender = email.get("sender", email.get("sender_name", "") or "") or ""
            date = email.get("date", "") or ""
            if subject:
                items.append(
                    "<div style='margin-bottom: 0.5rem; padding-bottom: 0.3rem; border-bottom: 1px solid #e2e8f0;'>"
                    + f"<strong>{html_escape(subject)}</strong>"
                    + "<div style='font-size: 0.8rem; color: #718096; margin-top: 0.1rem;'>"
                    + f"{html_escape(sender)} {html_escape(date)}"
                    + "</div></div>"
                )

    list_html = "".join(items) if items else "<p>No emails available.</p>"

    return f"""<!DOCTYPE html>
<html lang="en" xmlns="http://www.w3.org/1999/html">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Emails - IS MU Student</title>
    <style>
        body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #333; }}
        h1 {{ color: #2d3748; border-bottom: 1px solid #e2e8f0; padding-bottom: 0.5rem; }}
        .email-entry {{ margin-bottom: 1rem; }}
        .email-subject {{ font-weight: bold; font-size: 1rem; }}
        .email-meta {{ font-size: 0.8rem; color: #718096; }}
        .empty {{ color: #718096; font-style: italic; }}
    </style>
    <meta http-equiv="Content-Security-Policy" content="default-src 'self'; img-src 'self' data:; style-src 'self'; script-nonce {{ nonce }}">
</head>
<body>
    <h1>Student Emails</h1>
    {list_html}
    <p class="empty" style="display: {'>' not in list_html and 'No email' or 'none'}">No emails available.</p>
</body>
</html>"""