# IS MU MCP Server (Masaryk University Study Assistant)

Model Context Protocol (MCP) server connecting AI agents to the Information System of Masaryk University (**IS MU** - `is.muni.cz`).

Allows LLM assistants (Claude, Cursor, Antigravity, Windsurf) to access enrolled courses, syllabi, study materials (extracting lecture slides, PDFs, code), homework vaults (*odevzdávárny*), personal timetables, grades (*poznámkové bloky*), noticeboards, university email, and more.

**Author:** David Skřeček

---

## Quick Setup for Non-Technical Users (AI Agent + Browser Login)

**No manual cookie copying needed.** Let your AI agent handle authentication via a browser window.

### Copy-Paste Prompt for Your AI Agent

> **Paste this into your AI agent (Claude, Cursor, etc.):**
>
> ```
> Set up the IS MU MCP server from https://github.com/davidskrecek/mcp-is-muni.git
>
> 1. Choose my permission profile:
>    - `read_only` (courses, timetable, grades, materials) — default, safest
>    - `read_and_mail` (above + read/send university email)
>    - `full` (above + submit homework)
>
> 2. Configure the MCP server in my client (Claude Desktop, Cursor, etc.)
>
> 3. Run browser login to authenticate:
>    `uv run --with playwright mcp-is-muni-auth --login`
>    (or `mcp-is-muni-auth --setup` for interactive profile selection + login)
> ```

### What Happens Next

1. Your agent configures the MCP server with your chosen profile
2. A browser window opens at `is.muni.cz`
3. You log in with your **UČO** and **password** (and 2FA if enabled)
4. Session cookies are saved automatically to `~/.config/mcp-is-muni/config.json`
5. Done — your agent can now access IS MU on your behalf

### Permission Profiles

| Profile | Scopes | Use Case |
|---------|--------|----------|
| `read_only` | `read` | Browse courses, syllabi, materials, timetable, grades, notices, search |
| `read_and_mail` | `read`, `mail_read`, `mail_send` | Above + read & send university email |
| `full` | `read`, `mail_read`, `mail_send`, `homework_submit` | Above + submit homework files |

> **Security:** Cookies never leave your machine. The agent only uses them locally to call IS MU APIs.

---

## Capabilities (27 MCP Tools)

| # | Tool | Parameters | Required Scope | Description |
|---|------|------------|----------------|-------------|
| 1 | `check_auth_status` | _none_ | — | Verifies active session. Returns student name, UČO, semester. |
| 2 | `set_session_cookies` | `cookie_string` | — | Configures session cookies from header, JSON, or token. |
| 3 | `get_permissions` | _none_ | — | Lists active scopes, available profiles, all scopes. |
| 4 | `get_enrolled_courses` | `semester` (opt) | `read` | Lists enrolled courses with links to materials/syllabi. |
| 5 | `get_course_details` | `course_code`, `faculty`, `semester` | `read` | Full syllabus, objectives, instructors, assessment, timetable. |
| 6 | `list_study_materials` | `course_code`, `folder_path` | `read` | Browses course materials repo (folders & files). |
| 7 | `read_study_material` | `url`, `max_pages`, `max_chars` | `read` | Extracts text from PDFs, HTML, code, plain text. |
| 8 | `get_interactive_syllabus` | `course_code`, `faculty`, `semester` | `read` | Week-by-week topics, assignments, linked resources. |
| 9 | `get_homework_vaults` | `course_code`, `semester`, `faculty` | `read` | Lists submission vaults (odevzdávárny) with URLs. |
| 10 | `submit_homework_file` | `vault_url_or_path`, `file_path`, `display_name`, `description`, `overwrite` | `homework_submit` | Uploads assignment file to a vault. |
| 11 | `get_student_timetable` | _none_ | `read` | Personal weekly schedule (lectures, labs, seminars). |
| 12 | `export_timetable_ics` | `output_path` (opt) | `read` | Exports timetable as RFC 5545 `.ics` calendar file. |
| 13 | `get_grades_and_notebooks` | `course_code` (opt) | `read` | Test points, homework scores, grades from poznámkové bloky. |
| 14 | `get_student_notices` | `limit` | `read` | Announcements from student noticeboard (nástěnka). |
| 15 | `search_is` | `query` | `read` | Searches people, courses, documents, publications. |
| 16 | `get_study_progress_check` | `study_id` (opt) | `read` | Official degree audit (Kontrola průchodu studiem). |
| 17 | `get_study_credit_summary` | `study_id` (opt) | `read` | Credits earned/enrolled/remaining per semester. |
| 18 | `get_registration_timeline` | `term_id` (opt) | `read` | Registration waves, enrolment & change periods per faculty. |
| 19 | `browse_course_catalogue` | `query`, `faculty`, `limit` | `read` | Finds elective/selective courses across all faculties. |
| 20 | `get_exam_dates` | `term_id`, `study_id` (opt) | `read` | Exam dates, reservations, capacities, deadlines. |
| 21 | `get_student_emails` | `folder`, `limit` | `mail_read` | Lists university emails (inbox, sent, spam, etc.). |
| 22 | `read_email_message` | `mail_id` | `mail_read` | Full email: headers, sender, recipients, body, download link. |
| 23 | `send_student_email` | `to`, `subject`, `body`, `cc`, `bcc`, `attachment_path` | `mail_send` | Sends email from university account with attachments. |
| 24 | `reply_student_email` | `mail_id`, `body`, `to`, `cc`, `bcc`, `attachment_path` | `mail_send` | Replies to/forwards a received email (auto-threads). |
| 25 | `download_email_attachment` | `mail_id`, `output_path` | `mail_read` | Downloads email attachment to local file. |
| 26 | `get_course_discussions` | `course_code`, `faculty`, `semester` | `read` | Fetches course discussion forum threads. |
| 27 | `get_course_ropots` | `course_code`, `faculty`, `semester` | `read` | Lists ROPOTs (interactive tests/quizzes) for a course. |

---

## Permissions & Scopes

Every tool requires specific **permission scopes**. The server enforces these at call time.

### Scope Definitions

| Scope | Description | Tools Requiring It |
|-------|-------------|-------------------|
| `read` | Read-only access to courses, materials, timetable, grades, notices, search, study progress, exams, catalogue | 1–20, 22, 26, 27 |
| `mail_read` | Read university email | 21, 22, 25 |
| `mail_send` | Send/reply university email | 23, 24 |
| `homework_submit` | Submit homework files to vaults | 10 |

### Profiles (Preset Scope Bundles)

```json
{
  "read_only": ["read"],
  "read_and_mail": ["read", "mail_read", "mail_send"],
  "full": ["read", "mail_read", "mail_send", "homework_submit"]
}
```

### Configuration Methods

1. **CLI Interactive Setup** (recommended):
   ```bash
   mcp-is-muni-auth --setup
   # Prompts for profile, then offers browser login
   ```

2. **CLI Direct**:
   ```bash
   mcp-is-muni-auth --scopes read_and_mail
   mcp-is-muni-auth --login
   ```

3. **Environment Variable** (for automation):
   ```bash
   export IS_MUNI_SCOPES=full
   # or comma-separated:
   export IS_MUNI_SCOPES="read,mail_read,mail_send"
   ```

4. **Via Agent** (using `set_session_cookies` + `get_permissions`):
   - Agent can call `get_permissions` to see current scopes
   - User tells agent which profile they want
   - Agent instructs user to run `mcp-is-muni-auth --scopes <profile> --login`

### Scope Enforcement

- Tools **without** a required scope raise `ISMuniPermissionError` with a clear message
- `check_auth_status`, `set_session_cookies`, `get_permissions` work with **no scopes**
- Scopes are checked **per-call** — changing config takes effect immediately

---

## Modular Async Architecture

```
mcp_is_muni/
├── config.py          # XDG config, cookie parsing, scopes, profiles
├── auth.py            # CLI: browser login, interactive setup, cookie management
├── client.py          # ISMuniClient: HTTP session, retry/backoff, rate limiting
├── server.py          # FastMCP server: 25 tools, scope gating, global client
├── exceptions.py      # Typed exception hierarchy
└── modules/
    ├── courses.py     # Courses, syllabus, catalogue, registration, discussions, ROPOTs
    ├── materials.py   # Study materials (PDF/HTML/text), homework vaults, submission
    ├── study.py       # Timetable, grades, notices, search, progress, credits, exams
    └── mail.py        # Email listing, reading, sending, replying, attachments
```

### Key Design Decisions

| Concern | Implementation |
|---------|----------------|
| **Async HTTP** | `httpx.AsyncClient` with connection pooling, explicit timeouts |
| **Retry/Backoff** | Exponential backoff (4 attempts) on 5xx, network errors, 429 |
| **Rate Limiting** | Token bucket (default 8 req/s, burst 8) per client instance |
| **Auth** | Secure `__Host-` prefixed cookies; auto-detect login redirects |
| **HTML Parsing** | `BeautifulSoup` + `lxml`; robust selectors with fallbacks |
| **PDF Extraction** | `pypdf` in thread pool (non-blocking) |
| **Config Isolation** | XDG `~/.config/mcp-is-muni/`; env overrides (`IS_MUNI_COOKIE`, `IS_MUNI_SCOPES`) |
| **Scope Gating** | Decorator-like `require_scope()` check at tool entry |
| **Testing** | 100% mocked (`respx` for HTTP, `tmp_path` for config); zero live calls |

### Extending the Server

1. Add a new module in `modules/` (e.g., `calendar.py`)
2. Implement async methods taking `ISMuniClient` as first arg
3. Register in `modules/__init__.py`
4. Add tool in `server.py` with `@mcp.tool()` and `require_scope(...)`
5. Add tests in `tests/` following existing patterns

---

## Quickstart & Agent Integration

### Option 1: Run via `uvx` from GitHub (Recommended)

Requires [`uv`](https://docs.astral.sh/uv/).

#### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "is-muni": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/davidskrecek/mcp-is-muni.git",
        "mcp-is-muni"
      ],
      "env": {
        "IS_MUNI_COOKIE": "__Host-issession=YOUR_SESSION; __Host-iscreds=YOUR_CREDS"
      }
    }
  }
}
```

#### Cursor (`.cursor/mcp.json`) / Antigravity / Windsurf
```json
{
  "mcpServers": {
    "is-muni": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/davidskrecek/mcp-is-muni.git",
        "mcp-is-muni"
      ]
    }
  }
}
```

### Option 2: Local Installation

```bash
git clone https://github.com/davidskrecek/mcp-is-muni.git
cd mcp-is-muni
uv run mcp-is-muni
```

Or install in your environment:
```bash
pip install .
mcp-is-muni
```

MCP Client config for local install:
```json
{
  "mcpServers": {
    "is-muni": {
      "command": "uv",
      "args": [
        "run",
        "--directory",
        "/absolute/path/to/mcp-is-muni",
        "mcp-is-muni"
      ]
    }
  }
}
```

---

## Authentication Setup (Manual)

If you prefer to obtain cookies manually:

### Step 1: Get Cookies from Browser
1. Log in to [https://is.muni.cz/auth/student/?lang=en](https://is.muni.cz/auth/student/?lang=en)
2. Open Developer Tools (`F12`) → **Network** tab
3. Refresh page, click first request (`student/?lang=en`)
4. In **Request Headers**, copy `Cookie:` value (e.g. `__Host-issession=...; __Host-iscreds=...`)

### Step 2: Configure

**Method A: CLI Helper**
```bash
mcp-is-muni-auth --cookie "__Host-issession=...; __Host-iscreds=..."
mcp-is-muni-auth --status  # Verify
```

**Method B: Environment Variable**
```bash
export IS_MUNI_COOKIE="__Host-issession=...; __Host-iscreds=..."
```

**Method C: Agent Tool**
> *"Use tool `set_session_cookies` with `__Host-issession=...; __Host-iscreds=...`"*

Credentials saved to `~/.config/mcp-is-muni/config.json`.

---

## Development

### Run Tests (All Mocked, Zero Network Calls)
```bash
uv run pytest -v
uv run ruff check mcp_is_muni tests
uv run mypy mcp_is_muni
```

### CI Pipeline
- **Trigger**: Push/PR to `main`
- **Steps**: Python 3.11 → `uv sync --dev` → `ruff` → `mypy` → `pytest`
- **Artifacts**: Built package (`uv build`)

---

## Contributing & Issues

* **Issues & Bug Reports**: [GitHub Issues](https://github.com/davidskrecek/mcp-is-muni/issues)
* **Pull Requests**: Required for all changes. See [CONTRIBUTING.md](CONTRIBUTING.md).

---

## License

MIT
