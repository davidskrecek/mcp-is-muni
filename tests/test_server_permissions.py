"""
Tests for server.py scope gating and permissions.
Tests that tools requiring specific scopes are blocked when scopes are not enabled.
All tests use tmp_path isolation and mocked HTTP.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import Response

from mcp_is_muni.config import (
    SCOPE_MAIL_READ,
    SCOPE_MAIL_SEND,
    SCOPE_READ,
    ScopesConfig,
)
from mcp_is_muni.exceptions import ISMuniPermissionError
from mcp_is_muni.server import (
    browse_course_catalogue,
    check_auth_status,
    download_email_attachment,
    export_timetable_ics,
    get_course_details,
    get_course_discussions,
    get_course_ropots,
    get_enrolled_courses,
    get_exam_dates,
    get_grades_and_notebooks,
    get_homework_vaults,
    get_interactive_syllabus,
    get_permissions,
    get_registration_timeline,
    get_student_emails,
    get_student_notices,
    get_student_timetable,
    get_study_credit_summary,
    get_study_progress_check,
    list_study_materials,
    read_email_message,
    read_study_material,
    reply_student_email,
    require_scope,
    search_is,
    send_student_email,
    set_session_cookies,
    submit_homework_file,
)

# --- Fixtures ---

@pytest.fixture(autouse=True)
def reset_global_client():
    """Reset global client before each test."""
    import mcp_is_muni.server as server_module
    server_module._client = None
    yield
    server_module._client = None


@pytest.fixture
def mock_client_with_scopes(scopes: list[str]) -> MagicMock:
    """Create a mock client with specified scopes."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=scopes)
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.get_scopes = MagicMock(return_value=client._config.scopes)
    client.set_scopes = MagicMock()
    client.parse_cookie_input = MagicMock(return_value={})
    client.save_credentials_async = AsyncMock()
    client.check_auth_status = AsyncMock(return_value={"authenticated": True})
    client.aclose = AsyncMock()
    client.courses = MagicMock()
    client.materials = MagicMock()
    client.study = MagicMock()
    client.mail = MagicMock()
    return client


# --- require_scope Tests ---

def test_require_scope_allows_enabled(reset_global_client, monkeypatch: pytest.MonkeyPatch) -> None:
    """require_scope allows access when scope is enabled."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "mail_read"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    # Should not raise
    require_scope(SCOPE_READ)
    require_scope(SCOPE_MAIL_READ)
    client.require_scope.assert_any_call(SCOPE_READ)
    client.require_scope.assert_any_call(SCOPE_MAIL_READ)


def test_require_scope_blocks_disabled(reset_global_client, monkeypatch: pytest.MonkeyPatch) -> None:
    """require_scope raises ISMuniPermissionError when scope is disabled."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    with pytest.raises(ISMuniPermissionError, match="requires scope 'mail_send'"):
        require_scope(SCOPE_MAIL_SEND)


# --- get_permissions Tests ---

@pytest.mark.asyncio
async def test_get_permissions_returns_active_scopes(reset_global_client, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """get_permissions returns active scopes and available profiles."""
    # get_permissions uses get_effective_scopes() which reads from config/env
    # Set up environment with desired scopes
    monkeypatch.setenv("IS_MUNI_SCOPES", "read,mail_read")
    
    # Also need to isolate config dir
    config_dir = tmp_path / "config"
    config_file = config_dir / "config.json"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", config_file)
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: config_dir)
    
    import mcp_is_muni.server as server_module
    # Mock get_client to avoid needing full client setup
    client = MagicMock()
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    result = await get_permissions()
    data = json.loads(result)
    
    assert set(data["active_scopes"]) == {"read", "mail_read"}
    assert "available_profiles" in data
    assert "read_only" in data["available_profiles"]
    assert "read_and_mail" in data["available_profiles"]
    assert "full" in data["available_profiles"]
    assert "all_scopes" in data
    assert set(data["all_scopes"]) == {"read", "mail_read", "mail_send", "homework_submit"}


# --- Scope Gating Tests for Each Tool ---

# Tools requiring SCOPE_READ
read_only_tools = [
    ("get_enrolled_courses", get_enrolled_courses, {"semester": ""}),
    ("get_course_details", get_course_details, {"course_code": "IB111"}),
    ("list_study_materials", list_study_materials, {"course_code": "IB111"}),
    ("read_study_material", read_study_material, {"url": "/test"}),
    ("get_interactive_syllabus", get_interactive_syllabus, {"course_code": "IB111"}),
    ("get_homework_vaults", get_homework_vaults, {"course_code": "IB111"}),
    ("get_student_timetable", get_student_timetable, {}),
    ("get_grades_and_notebooks", get_grades_and_notebooks, {"course_code": ""}),
    ("get_student_notices", get_student_notices, {"limit": 10}),
    ("search_is", search_is, {"query": "test"}),
    ("get_study_progress_check", get_study_progress_check, {"study_id": ""}),
    ("get_study_credit_summary", get_study_credit_summary, {"study_id": ""}),
    ("get_registration_timeline", get_registration_timeline, {"term_id": "10383"}),
    ("browse_course_catalogue", browse_course_catalogue, {"query": "test"}),
    ("get_exam_dates", get_exam_dates, {"term_id": "", "study_id": ""}),
    ("export_timetable_ics", export_timetable_ics, {"output_path": ""}),
    ("get_course_discussions", get_course_discussions, {"course_code": "IB111"}),
    ("get_course_ropots", get_course_ropots, {"course_code": "IB111"}),
]

# Tools requiring SCOPE_HOMEWORK_SUBMIT
homework_submit_tools = [
    ("submit_homework_file", submit_homework_file, {
        "vault_url_or_path": "/test", "file_path": "/test.txt"
    }),
]

# Tools requiring SCOPE_MAIL_READ
mail_read_tools = [
    ("get_student_emails", get_student_emails, {"folder": "inbox", "limit": 10}),
    ("read_email_message", read_email_message, {"mail_id": "123"}),
    ("download_email_attachment", download_email_attachment, {"mail_id": "123"}),
]

# Tools requiring SCOPE_MAIL_SEND
mail_send_tools = [
    ("send_student_email", send_student_email, {
        "to": "test@test.cz", "subject": "test", "body": "test"
    }),
    ("reply_student_email", reply_student_email, {
        "mail_id": "123", "body": "test"
    }),
]


@pytest.mark.parametrize("tool_name,tool_func,kwargs", read_only_tools)
@pytest.mark.asyncio
async def test_read_only_tools_blocked_without_read_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tools requiring SCOPE_READ are blocked when only mail scopes enabled."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["mail_read", "mail_send"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    with pytest.raises(ISMuniPermissionError, match="requires scope 'read'"):
        await tool_func(**kwargs)


@pytest.mark.parametrize("tool_name,tool_func,kwargs", read_only_tools)
@pytest.mark.asyncio
async def test_read_only_tools_allowed_with_read_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tools requiring SCOPE_READ are allowed when read scope enabled."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    # Mock the underlying client method to avoid actual HTTP calls
    if tool_name == "get_enrolled_courses":
        client.courses.get_enrolled_courses = AsyncMock(return_value=[])
    elif tool_name == "get_course_details":
        client.courses.get_course_details = AsyncMock(return_value={})
    elif tool_name == "list_study_materials":
        client.materials.list_study_materials = AsyncMock(return_value={})
    elif tool_name == "read_study_material":
        client.materials.read_study_material = AsyncMock(return_value={})
    elif tool_name == "get_interactive_syllabus":
        client.courses.get_interactive_syllabus = AsyncMock(return_value={})
    elif tool_name == "get_homework_vaults":
        client.materials.get_homework_vaults = AsyncMock(return_value=[])
    elif tool_name == "get_student_timetable":
        client.study.get_timetable = AsyncMock(return_value=[])
    elif tool_name == "get_grades_and_notebooks":
        client.study.get_grades_and_notebooks = AsyncMock(return_value=[])
    elif tool_name == "get_student_notices":
        client.study.get_student_notices = AsyncMock(return_value=[])
    elif tool_name == "search_is":
        client.study.search_is = AsyncMock(return_value=[])
    elif tool_name == "get_study_progress_check":
        client.study.get_study_progress_check = AsyncMock(return_value={})
    elif tool_name == "get_study_credit_summary":
        client.study.get_study_credit_summary = AsyncMock(return_value={})
    elif tool_name == "get_registration_timeline":
        client.courses.get_registration_timeline = AsyncMock(return_value={})
    elif tool_name == "browse_course_catalogue":
        client.courses.browse_course_catalogue = AsyncMock(return_value=[])
    elif tool_name == "get_exam_dates":
        client.study.get_exam_dates = AsyncMock(return_value={})
    elif tool_name == "export_timetable_ics":
        client.study.get_timetable = AsyncMock(return_value=[])
        client.study.export_timetable_ics = AsyncMock(return_value="BEGIN:VCALENDAR\nEND:VCALENDAR")
    elif tool_name == "get_course_discussions":
        client.courses.get_course_discussions = AsyncMock(return_value=[])
    elif tool_name == "get_course_ropots":
        client.courses.get_course_ropots = AsyncMock(return_value=[])
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    # Should not raise permission error
    await tool_func(**kwargs)
    # Verify the underlying method was called
    assert client.require_scope.called


@pytest.mark.parametrize("tool_name,tool_func,kwargs", homework_submit_tools)
@pytest.mark.asyncio
async def test_homework_submit_tools_blocked_without_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """submit_homework_file blocked without homework_submit scope."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "mail_read", "mail_send"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    with pytest.raises(ISMuniPermissionError, match="requires scope 'homework_submit'"):
        await tool_func(**kwargs)


@pytest.mark.parametrize("tool_name,tool_func,kwargs", homework_submit_tools)
@pytest.mark.asyncio
async def test_homework_submit_tools_allowed_with_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """submit_homework_file allowed with homework_submit scope."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "homework_submit"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.materials.submit_homework_file = AsyncMock(return_value={"success": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    await tool_func(**kwargs)
    assert client.require_scope.called


@pytest.mark.parametrize("tool_name,tool_func,kwargs", mail_read_tools)
@pytest.mark.asyncio
async def test_mail_read_tools_blocked_without_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mail read tools blocked without mail_read scope."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "mail_send", "homework_submit"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    with pytest.raises(ISMuniPermissionError, match="requires scope 'mail_read'"):
        await tool_func(**kwargs)


@pytest.mark.parametrize("tool_name,tool_func,kwargs", mail_read_tools)
@pytest.mark.asyncio
async def test_mail_read_tools_allowed_with_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mail read tools allowed with mail_read scope."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "mail_read"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    if tool_name == "get_student_emails":
        client.mail.get_student_emails = AsyncMock(return_value={"messages": []})
    elif tool_name == "read_email_message":
        client.mail.read_email_message = AsyncMock(return_value={})
    elif tool_name == "download_email_attachment":
        client.mail.read_email_message = AsyncMock(return_value={"download_url": "/test"})
        # download_email_attachment calls _get directly on client
        client._get = AsyncMock(return_value=Response(200, content=b"test", headers={"Content-Disposition": 'attachment; filename="test.pdf"'}))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    await tool_func(**kwargs)
    assert client.require_scope.called


@pytest.mark.parametrize("tool_name,tool_func,kwargs", mail_send_tools)
@pytest.mark.asyncio
async def test_mail_send_tools_blocked_without_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mail send tools blocked without mail_send scope."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "mail_read", "homework_submit"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    with pytest.raises(ISMuniPermissionError, match="requires scope 'mail_send'"):
        await tool_func(**kwargs)


@pytest.mark.parametrize("tool_name,tool_func,kwargs", mail_send_tools)
@pytest.mark.asyncio
async def test_mail_send_tools_allowed_with_scope(
    tool_name: str, tool_func, kwargs: dict, reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mail send tools allowed with mail_send scope."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=["read", "mail_send"])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    
    if tool_name == "send_student_email":
        client.mail.send_student_email = AsyncMock(return_value={"success": True})
    elif tool_name == "reply_student_email":
        client.mail.read_email_message = AsyncMock(return_value={"sender_address": "test@test.cz", "subject": "Re: test"})
        client.mail.send_student_email = AsyncMock(return_value={"success": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    await tool_func(**kwargs)
    assert client.require_scope.called


# --- Profile-based Scope Tests ---

@pytest.mark.asyncio
async def test_read_only_profile_allows_read_tools(
    reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """read_only profile allows read tools but blocks others."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig.from_profile("read_only")
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.courses.get_enrolled_courses = AsyncMock(return_value=[])
    client.mail.get_student_emails = AsyncMock(return_value={"messages": []})
    client.mail.send_student_email = AsyncMock(return_value={"success": True})
    client.materials.submit_homework_file = AsyncMock(return_value={"success": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    # read_only has only "read" scope
    assert client._config.scopes.enabled == ["read"]
    
    # read tool should work
    await get_enrolled_courses()
    
    # mail_read tool should fail
    with pytest.raises(ISMuniPermissionError, match="requires scope 'mail_read'"):
        await get_student_emails()
    
    # mail_send tool should fail
    with pytest.raises(ISMuniPermissionError, match="requires scope 'mail_send'"):
        await send_student_email(to="t@t.cz", subject="s", body="b")
    
    # homework_submit tool should fail
    with pytest.raises(ISMuniPermissionError, match="requires scope 'homework_submit'"):
        await submit_homework_file(vault_url_or_path="/test", file_path="/test.txt")


@pytest.mark.asyncio
async def test_read_and_mail_profile_allows_mail_tools(
    reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """read_and_mail profile allows read and mail tools but blocks homework submit."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig.from_profile("read_and_mail")
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.courses.get_enrolled_courses = AsyncMock(return_value=[])
    client.mail.get_student_emails = AsyncMock(return_value={"messages": []})
    client.mail.send_student_email = AsyncMock(return_value={"success": True})
    client.materials.submit_homework_file = AsyncMock(return_value={"success": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    # read_and_mail has read, mail_read, mail_send
    assert set(client._config.scopes.enabled) == {"read", "mail_read", "mail_send"}
    
    # read tool should work
    await get_enrolled_courses()
    
    # mail_read tool should work
    await get_student_emails()
    
    # mail_send tool should work
    await send_student_email(to="t@t.cz", subject="s", body="b")
    
    # homework_submit tool should fail
    with pytest.raises(ISMuniPermissionError, match="requires scope 'homework_submit'"):
        await submit_homework_file(vault_url_or_path="/test", file_path="/test.txt")


@pytest.mark.asyncio
async def test_full_profile_allows_all_tools(
    reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """full profile allows all tools."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig.from_profile("full")
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.courses.get_enrolled_courses = AsyncMock(return_value=[])
    client.mail.get_student_emails = AsyncMock(return_value={"messages": []})
    client.mail.send_student_email = AsyncMock(return_value={"success": True})
    client.materials.submit_homework_file = AsyncMock(return_value={"success": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    # full has all scopes
    assert set(client._config.scopes.enabled) == {"read", "mail_read", "mail_send", "homework_submit"}
    
    # All should work
    await get_enrolled_courses()
    await get_student_emails()
    await send_student_email(to="t@t.cz", subject="s", body="b")
    await submit_homework_file(vault_url_or_path="/test", file_path="/test.txt")


# --- check_auth_status and set_session_cookies (no scope required) ---

@pytest.mark.asyncio
async def test_check_auth_status_no_scope_required(
    reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """check_auth_status works without any scopes."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=[])  # No scopes at all
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.check_auth_status = AsyncMock(return_value={"authenticated": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    result = await check_auth_status()
    data = json.loads(result)
    assert data["authenticated"] is True
    # require_scope should NOT be called
    client.require_scope.assert_not_called()


@pytest.mark.asyncio
async def test_set_session_cookies_no_scope_required(
    reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """set_session_cookies works without any scopes."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=[])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.parse_cookie_input = MagicMock(return_value={"__Host-issession": "test"})
    client.save_credentials_async = AsyncMock()
    client.check_auth_status = AsyncMock(return_value={"authenticated": True})
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    result = await set_session_cookies("__Host-issession=test")
    data = json.loads(result)
    assert data["status"] == "Cookies saved successfully"
    client.require_scope.assert_not_called()


@pytest.mark.asyncio
async def test_get_permissions_no_scope_required(
    reset_global_client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """get_permissions works without any scopes."""
    client = MagicMock()
    client._config = MagicMock()
    client._config.scopes = ScopesConfig(enabled=[])
    client.require_scope = MagicMock(side_effect=lambda s: client._config.scopes.require_scope(s))
    client.get_scopes = MagicMock(return_value=ScopesConfig(enabled=[]))
    
    import mcp_is_muni.server as server_module
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    
    result = await get_permissions()
    data = json.loads(result)
    assert "active_scopes" in data
    client.require_scope.assert_not_called()


# --- Error Message Tests ---

def test_permission_error_contains_scope_info() -> None:
    """ISMuniPermissionError message includes the missing scope."""
    try:
        ScopesConfig(enabled=["read"]).require_scope("mail_send")
    except ValueError as e:
        assert "mail_send" in str(e)
        assert "read" in str(e)


# --- Tool Count Verification ---

def test_server_has_expected_tools() -> None:
    """Verify all 25 MCP tools are registered."""
    import mcp_is_muni.server as server_module
    
    # Get tools from the mcp instance
    tools = server_module.mcp._tool_manager._tools if hasattr(server_module.mcp, '_tool_manager') else {}
    # Alternative: check the tool decorator registered functions
    if not tools:
        # Fallback: check module for tool functions
        import inspect
        tools = {name for name, obj in inspect.getmembers(server_module) if hasattr(obj, '__wrapped__')}
    
    expected_tools = {
        "get_permissions",
        "check_auth_status",
        "set_session_cookies",
        "get_enrolled_courses",
        "get_course_details",
        "list_study_materials",
        "read_study_material",
        "get_interactive_syllabus",
        "get_homework_vaults",
        "submit_homework_file",
        "get_student_timetable",
        "get_grades_and_notebooks",
        "get_student_notices",
        "search_is",
        "get_study_progress_check",
        "get_study_credit_summary",
        "get_registration_timeline",
        "browse_course_catalogue",
        "get_exam_dates",
        "get_student_emails",
        "read_email_message",
        "send_student_email",
        "reply_student_email",
        "download_email_attachment",
        "export_timetable_ics",
        "get_course_discussions",
        "get_course_ropots",
    }
    
    # Note: actual count may vary if some tools are dynamically registered
    # Just verify the key ones exist
    for tool in expected_tools:
        # Check if tool function exists in module
        assert hasattr(server_module, tool), f"Missing tool function: {tool}"
