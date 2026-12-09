"""
FastMCP Server for Masaryk University Information System (IS MU)
"""

from __future__ import annotations

import asyncio
import json
import logging
import signal
import sys

from fastmcp import FastMCP

from .client import ISMuniClient
from .config import (
    ALL_SCOPES,
    PROFILES,
    SCOPE_HOMEWORK_SUBMIT,
    SCOPE_MAIL_READ,
    SCOPE_MAIL_SEND,
    SCOPE_READ,
    ScopesConfig,
    get_effective_scopes,
)
from .exceptions import ISMuniPermissionError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mcp_is_muni.server")

mcp = FastMCP(
    name="is-muni",
    instructions=(
        "You are an academic study assistant connected directly to the Masaryk University "
        "Information System (IS MU, is.muni.cz). You can retrieve enrolled courses, course syllabi, "
        "study materials (slides, PDFs, documents), interactive weekly syllabi, homework vaults, "
        "timetables, grades, and noticeboards. If authentication is not configured or expired, instruct "
        "the user to provide their session cookies using `set_session_cookies` or the `mcp-is-muni-auth` CLI."
    ),
)

# Global client instance
_client: ISMuniClient | None = None


def get_client() -> ISMuniClient:
    """Get or create the global client instance."""
    global _client
    if _client is None:
        _client = ISMuniClient()
    return _client


def require_scope(scope: str) -> None:
    """Check if the required scope is enabled, raise if not."""
    client = get_client()
    try:
        client.require_scope(scope)
    except ValueError as e:
        raise ISMuniPermissionError(str(e)) from e


@mcp.tool()
async def get_permissions() -> str:
    """
    Get current active permission scopes and available profiles.
    Always allowed (no scope required).
    """
    scopes = get_effective_scopes()
    return json.dumps({
        "active_scopes": scopes.enabled,
        "available_profiles": dict(PROFILES.items()),
        "all_scopes": sorted(ALL_SCOPES),
    }, indent=2, ensure_ascii=False)


@mcp.tool()
async def check_auth_status() -> str:
    """
    Check whether the IS MU client is authenticated.
    Returns student profile information (Name, UČO, semester) or setup instructions if unauthenticated.
    """
    client = get_client()
    status = await client.check_auth_status()
    return json.dumps(status, indent=2, ensure_ascii=False)


@mcp.tool()
async def set_session_cookies(cookie_string: str) -> str:
    """
    Configure session cookies for IS MU authentication.
    
    Accepts:
    - Raw Cookie HTTP header: "__Host-issession=...; __Host-iscreds=..."
    - JSON array/object exported from browser extensions
    - Single session token string
    
    Persists configuration to ~/.config/mcp-is-muni/config.json.
    """
    client = get_client()
    parsed = client.parse_cookie_input(cookie_string)
    if not parsed:
        return "Error: No valid cookies parsed from input string."
    await client.save_credentials_async(parsed)
    status = await client.check_auth_status()
    return json.dumps({
        "status": "Cookies saved successfully",
        "auth_verification": status
    }, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_enrolled_courses(semester: str = "") -> str:
    """
    Retrieve all enrolled courses for the student from https://is.muni.cz/auth/student/?lang=en.
    
    Args:
        semester: Optional semester code (e.g. 'jaro2026', 'podzim2026'). If omitted, current semester is used.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    courses = await client.courses.get_enrolled_courses(semester=semester)
    return json.dumps(courses, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_course_details(course_code: str, faculty: str = "", semester: str = "") -> str:
    """
    Get full course details, syllabus, objectives, lecture/seminar instructors,
    assessment rules, timetable, and recommended literature.
    
    Args:
        course_code: Course code (e.g. 'IB111', 'PB071', 'PV281').
        faculty: Optional faculty acronym (e.g. 'fi', 'sci', 'fss', 'econ', 'med', 'phil').
        semester: Optional semester code (e.g. 'autumn2026', 'podzim2026').
    """
    require_scope(SCOPE_READ)
    client = get_client()
    details = await client.courses.get_course_details(course_code, faculty=faculty, semester=semester)
    return json.dumps(details, indent=2, ensure_ascii=False)


@mcp.tool()
async def list_study_materials(course_code: str, folder_path: str = "") -> str:
    """
    List files and folders in the course study materials repository (učební materiály).
    
    Args:
        course_code: Course code (e.g. 'PV281').
        folder_path: Optional relative folder path or subfolder URL.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    materials = await client.materials.list_study_materials(course_code, folder_path=folder_path)
    return json.dumps(materials, indent=2, ensure_ascii=False)


@mcp.tool()
async def read_study_material(url: str, max_pages: int = 15, max_chars: int = 25000) -> str:
    """
    Download and extract textual content from a study material (PDF slides, HTML, code, or TXT).
    Allows the AI assistant to read lecture materials, assignments, or slides and summarize or explain them.
    
    Args:
        url: Full URL or relative path to the file in IS MU.
        max_pages: Maximum number of PDF pages to extract (default 15).
        max_chars: Maximum characters to return (default 25000).
    """
    require_scope(SCOPE_READ)
    client = get_client()
    result = await client.materials.read_study_material(url, max_pages=max_pages, max_chars=max_chars)
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_interactive_syllabus(course_code: str, faculty: str = "", semester: str = "") -> str:
    """
    Fetch the interactive syllabus (interaktivní osnova) showing week-by-week topic outline,
    homework assignments, reading tasks, and linked lecture resources.
    
    Args:
        course_code: Course code (e.g. 'PV281').
        faculty: Optional faculty acronym (e.g. 'fi').
        semester: Optional semester code.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    syllabus = await client.courses.get_interactive_syllabus(course_code, faculty=faculty, semester=semester)
    return json.dumps(syllabus, indent=2, ensure_ascii=False)


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/homework"}})
async def get_homework_vaults(course_code: str, semester: str = "podzim2026", faculty: str = "fi") -> str:
    """
    List homework submission vaults (odevzdávárny), assignment instructions, and direct upload URLs for a course.
    
    Args:
        course_code: Course code (e.g. 'PA103', 'PV281', 'PV179').
        semester: Semester slug (default 'podzim2026').
        faculty: Faculty slug (default 'fi').
    """
    require_scope(SCOPE_READ)
    client = get_client()
    vaults = await client.materials.get_homework_vaults(course_code, semester=semester, faculty=faculty)
    return json.dumps(vaults, indent=2, ensure_ascii=False)


@mcp.tool()
async def submit_homework_file(
    vault_url_or_path: str,
    file_path: str,
    display_name: str = "",
    description: str = "",
    overwrite: bool = True,
) -> str:
    """
    Upload and submit an assignment file into an IS MU homework vault (odevzdávárna) or folder.
    
    Args:
        vault_url_or_path: Target folder URL or relative path (e.g. '/auth/el/fi/podzim2026/PA103/ode/design_patterns/').
        file_path: Local filesystem path to the file to upload.
        display_name: Optional custom title/name of the file in IS MU (defaults to filename).
        description: Optional note/comment for the uploaded submission.
        overwrite: If True, overwrites existing file with same name. If False, reports error on collision.
    """
    require_scope(SCOPE_HOMEWORK_SUBMIT)
    client = get_client()
    result = await client.materials.submit_homework_file(
        vault_url_or_path=vault_url_or_path,
        file_path=file_path,
        display_name=display_name,
        description=description,
        overwrite=overwrite,
    )
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/timetable"}})
async def get_student_timetable() -> str:
    """
    Fetch the student's personal timetable (lectures, seminars, labs, rooms, and times)
    from https://is.muni.cz/auth/student/rozvrh?lang=en.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    timetable = await client.study.get_timetable()
    return json.dumps(timetable, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_grades_and_notebooks(course_code: str = "") -> str:
    """
    Fetch student evaluation records, test points, homework scores, and grades
    from course evaluation notebooks (poznámkové bloky).
    
    Args:
        course_code: Optional course code filter (e.g. 'PV281').
    """
    require_scope(SCOPE_READ)
    client = get_client()
    grades = await client.study.get_grades_and_notebooks(course_code=course_code)
    return json.dumps(grades, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_student_notices(limit: int = 10) -> str:
    """
    Fetch announcements, updates, and notices from the student noticeboard (nástěnka).
    
    Args:
        limit: Maximum number of recent notices to retrieve (default 10).
    """
    require_scope(SCOPE_READ)
    client = get_client()
    notices = await client.study.get_student_notices(limit=limit)
    return json.dumps(notices, indent=2, ensure_ascii=False)


@mcp.tool()
async def search_is(query: str) -> str:
    """
    Search people (teachers/students), courses, documents, and publications in IS MU.
    
    Args:
        query: Search term (e.g. teacher name, course code, topic).
    """
    require_scope(SCOPE_READ)
    client = get_client()
    results = await client.study.search_is(query)
    return json.dumps(results, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_study_progress_check(study_id: str = "") -> str:
    """
    Perform official degree audit check (Kontrola průchodu studiem) using assigned monitoring templates.
    Returns status of all required course groups, completed courses, enrolled courses, and missing requirements.
    
    Args:
        study_id: Optional student study identifier (e.g. '1234567'). Auto-discovered if omitted.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    audit = await client.study.get_study_progress_check(study_id=study_id)
    return json.dumps(audit, indent=2, ensure_ascii=False)


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/study-progress"}})
async def get_study_credit_summary(study_id: str = "") -> str:
    """
    Retrieve student's academic credit progress, earned credits per semester, currently enrolled credits,
    and remaining credits required for graduation.
    
    Args:
        study_id: Optional student study identifier (e.g. '1234567'). Auto-discovered if omitted.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    summary = await client.study.get_study_credit_summary(study_id=study_id)
    return json.dumps(summary, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_registration_timeline(term_id: str = "10383") -> str:
    """
    Retrieve course registration waves, enrolment periods, and change periods across all university faculties.
    Displays student credit standing, registration shift, and exact opening dates.
    
    Args:
        term_id: Term ID (default '10383' for Spring 2027; '10103' for Autumn 2026).
    """
    require_scope(SCOPE_READ)
    client = get_client()
    timeline = await client.courses.get_registration_timeline(term_id=term_id)
    return json.dumps(timeline, indent=2, ensure_ascii=False)


@mcp.tool()
async def browse_course_catalogue(query: str, faculty: str = "", limit: int = 25) -> str:
    """
    Search and discover elective (volitelné - category C) and selective courses across all university faculties.
    
    Args:
        query: Search keywords (e.g. subject title, field, code prefix).
        faculty: Optional faculty acronym (e.g. 'fi', 'fss', 'econ', 'phil', 'sci', 'law', 'med').
        limit: Maximum results to return (default 25).
    """
    require_scope(SCOPE_READ)
    client = get_client()
    courses = await client.courses.browse_course_catalogue(query=query, faculty=faculty, limit=limit)
    return json.dumps(courses, indent=2, ensure_ascii=False)


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/exams"}})
async def get_exam_dates(term_id: str = "", study_id: str = "") -> str:
    """
    Retrieve upcoming examination dates, midterm test slots, enrolled reservations, capacities, and deadlines.
    
    Args:
        term_id: Optional semester term ID (e.g. '10103' for Autumn 2026). Defaults to active semester.
        study_id: Optional student study ID (e.g. '1234567'). Auto-discovered if omitted.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    exam_data = await client.study.get_exam_dates(term_id=term_id, study_id=study_id)
    return json.dumps(exam_data, indent=2, ensure_ascii=False)


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/emails"}})
async def get_student_emails(folder: str = "inbox", limit: int = 25) -> str:
    """
    Retrieve message list from university email (/auth/mail/), including read/unread flags, sender, date, and subject.
    
    Args:
        folder: Folder name ('inbox', 'sent', 'spam', 'trash', 'archive') or custom folder ID.
        limit: Maximum messages to retrieve (default 25).
    """
    require_scope(SCOPE_MAIL_READ)
    client = get_client()
    emails = await client.mail.get_student_emails(folder=folder, limit=limit)
    return json.dumps(emails, indent=2, ensure_ascii=False)


@mcp.tool()
async def read_email_message(mail_id: str) -> str:
    """
    Read full email message headers, sender, recipients, date, subject, body, and download link.
    
    Args:
        mail_id: Message identifier (e.g. '388608368').
    """
    require_scope(SCOPE_MAIL_READ)
    client = get_client()
    msg = await client.mail.read_email_message(mail_id=mail_id)
    return json.dumps(msg, indent=2, ensure_ascii=False)


@mcp.tool()
async def send_student_email(
    to: str,
    subject: str,
    body: str,
    cc: str = "",
    bcc: str = "",
    attachment_path: str = "",
) -> str:
    """
    Compose and send an email from student's university account (/auth/mail/) with optional attachments.
    
    Args:
        to: Recipient email address or UČO (e.g. '410452@mail.muni.cz' or '410452').
        subject: Email subject header.
        body: Plain text email body.
        cc: Optional CC recipients.
        bcc: Optional BCC recipients.
        attachment_path: Optional local path to file to attach.
    """
    require_scope(SCOPE_MAIL_SEND)
    client = get_client()
    result = await client.mail.send_student_email(
        to=to,
        subject=subject,
        body=body,
        cc=cc,
        bcc=bcc,
        attachment_path=attachment_path,
    )
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
async def reply_student_email(
    mail_id: str,
    body: str,
    to: str = "",
    cc: str = "",
    bcc: str = "",
    attachment_path: str = "",
) -> str:
    """
    Reply to a received university email (or forward it).
    Fetches the original message to extract subject, sender, and threading headers.
    
    Args:
        mail_id: Original message ID to reply to.
        body: Reply body text.
        to: Optional override recipient (defaults to original sender).
        cc: Optional CC recipients.
        bcc: Optional BCC recipients.
        attachment_path: Optional local path to file to attach.
    """
    require_scope(SCOPE_MAIL_SEND)
    client = get_client()
    
    # Read original message for threading info
    original = await client.mail.read_email_message(mail_id=mail_id)
    
    subject = original.get("subject", "")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    
    sender = original.get("sender_address", "") or original.get("sender", "")
    if not to and sender:
        to = sender
    
    # Build references header for threading
    # Note: IS MU mailer may not support In-Reply-To/References directly via form
    
    result = await client.mail.send_student_email(
        to=to,
        subject=subject,
        body=body,
        cc=cc,
        bcc=bcc,
        attachment_path=attachment_path,
    )
    result["reply_to_id"] = mail_id
    return json.dumps(result, indent=2, ensure_ascii=False)


@mcp.tool()
async def download_email_attachment(mail_id: str, output_path: str = "") -> str:
    """
    Download attachment(s) from a university email message.
    Saves to specified output path (or safe default in current directory).
    
    Args:
        mail_id: Message identifier.
        output_path: Optional output file or directory path. If directory, uses attachment filename.
    """
    require_scope(SCOPE_MAIL_READ)
    import asyncio
    from pathlib import Path
    
    client = get_client()
    msg = await client.mail.read_email_message(mail_id=mail_id)
    
    download_url = msg.get("download_url", "")
    if not download_url:
        return json.dumps({"error": "No attachment download link found for this message."}, indent=2)
    
    # Make absolute URL if relative
    if download_url.startswith("/"):
        download_url = f"https://is.muni.cz{download_url}"
    
    resp = await client._get(download_url)
    
    # Determine filename from Content-Disposition or URL
    import re
    cd = resp.headers.get("Content-Disposition", "")
    filename = "attachment"
    m = re.search(r'filename\*?=([^;"\']+)', cd)
    if m:
        filename = m.group(1).strip('"\'')
    else:
        m = re.search(r'/([^/]+)$', download_url)
        if m:
            filename = m.group(1)
    
    out_path = Path(output_path).expanduser() if output_path else Path.cwd() / filename
    if out_path.is_dir() or output_path.endswith("/") or output_path.endswith("\\"):
        out_path = out_path / filename
    
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Write file in thread pool to avoid blocking
    await asyncio.to_thread(out_path.write_bytes, resp.content)
    
    return json.dumps({
        "success": True,
        "saved_to": str(out_path),
        "size_bytes": len(resp.content),
        "filename": filename,
    }, indent=2, ensure_ascii=False)


@mcp.tool()
async def export_timetable_ics(output_path: str = "") -> str:
    """
    Export student timetable as RFC 5545 iCalendar (.ics) file.
    Converts get_student_timetable data into valid .ics format.
    
    Args:
        output_path: Optional file path to write .ics file. If omitted, returns .ics content as string.
    """
    require_scope(SCOPE_READ)
    import asyncio
    from datetime import datetime
    from pathlib import Path
    
    client = get_client()
    timetable = await client.study.get_timetable()
    
    # Build ICS content
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Masaryk University//IS MU Timetable//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:IS MU Student Timetable",
        "X-WR-TIMEZONE:Europe/Prague",
    ]
    
    # Parse timetable entries (structure varies, handle flexibly)
    for entry in timetable:
        if not isinstance(entry, dict):
            continue
        
        # Try to extract event details
        summary = entry.get("name") or entry.get("course") or entry.get("title") or "Event"
        location = entry.get("room") or entry.get("location") or ""
        description = entry.get("teacher") or entry.get("instructor") or ""
        
        # Time parsing - IS MU format varies
        dtstart = entry.get("start") or entry.get("dtstart")
        dtend = entry.get("end") or entry.get("dtend")
        day = entry.get("day") or entry.get("day_of_week")
        
        if not dtstart:
            # Try to construct from day + time
            time_str = entry.get("time") or entry.get("cas")
            if time_str and day:
                # This is a simplification - real implementation would need
                # proper parsing of Czech day names and time ranges
                pass
        
        # For now, create a basic event structure if we have enough info
        if dtstart and dtend and isinstance(dtstart, str) and "T" in dtstart:
                lines.extend([
                    "BEGIN:VEVENT",
                    f"UID:{hash((summary, dtstart, dtend))}@is.muni.cz",
                    f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
                    f"DTSTART:{dtstart.replace(':', '').replace('-', '')}Z" if 'Z' not in dtstart else f"DTSTART:{dtstart}",
                    f"DTEND:{dtend.replace(':', '').replace('-', '')}Z" if 'Z' not in dtend else f"DTEND:{dtend}",
                    f"SUMMARY:{summary}",
                ])
                if location:
                    lines.append(f"LOCATION:{location}")
                if description:
                    lines.append(f"DESCRIPTION:{description}")
                lines.append("END:VEVENT")
    
    lines.append("END:VCALENDAR")
    ics_content = "\r\n".join(lines)
    
    if output_path:
        out_path = Path(output_path).expanduser()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(out_path.write_text, ics_content, encoding="utf-8")
        return json.dumps({"success": True, "saved_to": str(out_path), "size_chars": len(ics_content)}, indent=2)
    
    return ics_content


@mcp.tool()
async def get_course_discussions(course_code: str, faculty: str = "", semester: str = "") -> str:
    """
    Fetch course discussion forum threads from IS MU.
    
    Args:
        course_code: Course code (e.g. 'PV281').
        faculty: Optional faculty acronym (e.g. 'fi').
        semester: Optional semester code.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    discussions = await client.courses.get_course_discussions(course_code, faculty=faculty, semester=semester)
    return json.dumps(discussions, indent=2, ensure_ascii=False)


@mcp.tool()
async def get_course_ropots(course_code: str, faculty: str = "", semester: str = "") -> str:
    """
    Fetch ROPOTs (interactive tests / quizzes) list for a course.
    
    Args:
        course_code: Course code (e.g. 'PV281').
        faculty: Optional faculty acronym (e.g. 'fi').
        semester: Optional semester code.
    """
    require_scope(SCOPE_READ)
    client = get_client()
    ropots = await client.courses.get_course_ropots(course_code, faculty=faculty, semester=semester)
    return json.dumps(ropots, indent=2, ensure_ascii=False)


async def cleanup() -> None:
    """Cleanup on shutdown."""
    global _client
    if _client:
        await _client.aclose()
        _client = None


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/setup"}})
async def configure_permissions(profile_or_scopes: str) -> str:
    """
    Configure permission scopes using a profile name or comma-separated scope list.

    Available profiles:
    - read_only: basic read access to courses and materials
    - read_and_mail: read access plus email reading and sending
    - full: all permissions including homework submission

    Or specify custom scopes: "read, mail_read, mail_send, homework_submit"

    This tool allows non-technical users to enable the necessary permissions
    without needing to know the scope names.
    """
    client = get_client()

    if profile_or_scopes in PROFILES:
        scopes = ScopesConfig.from_profile(profile_or_scopes)
    else:
        # Parse as custom scope list (comma or space separated)
        scope_list = [s.strip().lower() for s in profile_or_scopes.replace(",", " ").split() if s.strip()]
        scopes = ScopesConfig(enabled=scope_list)

    client.set_scopes(scopes)
    effective = get_effective_scopes()
    return json.dumps({
        "status": "Permissions configured",
        "enabled": scopes.enabled,
        "effective_scopes": effective.enabled,
    }, indent=2, ensure_ascii=False)


@mcp.tool(meta={"ui": {"resourceUri": "ui://mcp-is-muni/setup"}})
async def login_with_browser() -> str:
    """
    Provide browser login instructions for IS MU authentication.

    This tool guides the user through the browser-based login process
    to obtain session cookies. It can be used by non-technical users
    with the assistance of their AI agent.

    Returns setup instructions that the user (or their AI agent) can follow
    to complete authentication.
    """
    instructions = "=== IS MU Browser Login Setup ===\n\n"
    instructions += "1. A browser window will open to https://is.muni.cz/auth/student/\n"
    instructions += "2. Log in with your UČO and password\n"
    instructions += "3. Once logged in, the AI agent will automatically save your session cookies\n"
    instructions += "4. Run `mcp-is-muni-auth --status` to verify authentication\n\n"
    instructions += "Alternatively, use the AI agent's automated login:\n"
    instructions += "  - The agent can call `mcp-is-muni-auth --login` to launch the browser\n"
    instructions += "  - Or use the MCP tool `configure_permissions` followed by `login_with_browser`"
    return instructions
def main() -> None:
    # Register cleanup handler
    def signal_handler(sig: int, frame: object) -> None:
        asyncio.run(cleanup())
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    mcp.run()


if __name__ == "__main__":
    main()
