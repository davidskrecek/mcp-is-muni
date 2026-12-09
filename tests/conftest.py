"""
Pytest configuration and fixtures for mcp-is-muni tests.

All tests use mocked HTTP (respx) and isolated config (tmp_path).
No live network requests to is.muni.cz are ever made.
"""

from __future__ import annotations

# Ensure we use the local package
import sys
from pathlib import Path

import pytest
import respx
from httpx import Response

sys.path.insert(0, str(Path(__file__).parent.parent / "mcp_is_muni"))

from mcp_is_muni.client import ISMuniClient
from mcp_is_muni.config import (
    BASE_URL,
    ClientConfig,
    ScopesConfig,
)

# --- Config Isolation Fixtures ---

@pytest.fixture(autouse=True)
def isolate_config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    Isolate config directory to a temporary path for each test.
    This prevents tests from touching the real ~/.config/mcp-is-muni/config.json.
    """
    test_config_dir = tmp_path / "config"
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_DIR", test_config_dir)
    monkeypatch.setattr("mcp_is_muni.config.CONFIG_FILE", test_config_dir / "config.json")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg_config"))
    # Re-evaluate get_config_dir to use the patched env
    monkeypatch.setattr("mcp_is_muni.config.get_config_dir", lambda: test_config_dir)
    return test_config_dir


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove IS_MUNI_* environment variables for clean test state."""
    monkeypatch.delenv("IS_MUNI_COOKIE", raising=False)
    monkeypatch.delenv("IS_MUNI_SCOPES", raising=False)


# --- HTTP Mocking Fixtures ---

@pytest.fixture
def respx_mock() -> respx.MockRouter:
    """Provide a respx router for mocking HTTP requests to is.muni.cz."""
    with respx.mock(base_url=BASE_URL, assert_all_called=False) as router:
        yield router


@pytest.fixture
def mock_login_page(respx_mock: respx.MockRouter) -> None:
    """Mock the login page redirect response."""
    respx_mock.get("/auth/student/").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <h1>Login</h1>
            <form action="/login">
                <input name="username" />
                <input name="password" type="password" />
            </form>
            </body></html>
            """,
            url="https://muni.islogin.cz/login",
        )
    )


@pytest.fixture
def mock_authenticated_student_page(respx_mock: respx.MockRouter) -> None:
    """Mock authenticated student homepage with student info."""
    respx_mock.get("/auth/student/?lang=en").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <div id="identita">Jan Novák, 123456</div>
            <select name="obdobi">
                <option value="podzim2026" selected>Autumn 2026</option>
                <option value="jaro2027">Spring 2027</option>
            </select>
            <a href="/auth/predmety/predmet?kod=IB111&lang=en">IB111</a>
            <a href="/auth/predmety/predmet?kod=PB071&lang=en">PB071</a>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_course_page(respx_mock: respx.MockRouter) -> None:
    """Mock a course detail page."""
    respx_mock.get("/auth/predmety/predmet").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <h1>IB111 - Introduction to Computer Science</h1>
            <dl>
                <dt>Guarantor:</dt><dd>prof. RNDr. Jan Novák, Ph.D.</dd>
                <dt>Semester:</dt><dd>Autumn 2026</dd>
                <dt>Credits:</dt><dd>5</dd>
            </dl>
            <h2>Syllabus</h2>
            <p>Week 1: Introduction</p>
            <h2>Literature</h2>
            <p>Introduction to Algorithms</p>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_timetable_page(respx_mock: respx.MockRouter) -> None:
    """Mock the timetable page."""
    respx_mock.get("/auth/student/rozvrh?lang=en").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table class="rozvrh">
            <tr><th>Pondělí</th><td class="blok">IB111<br>Učebna A112<br>08:00-09:30</td></tr>
            <tr><th>Úterý</th><td class="blok">PB071<br>Učebna B220<br>10:00-11:30</td></tr>
            </table>
            <div>Semester: 23.9.2024 - 20.12.2024</div>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_email_inbox_page(respx_mock: respx.MockRouter) -> None:
    """Mock email inbox page."""
    respx_mock.get("/auth/mail/").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table>
            <tr id="mail_123" class="riadok_new">
                <td id="from_id_123" data-from_adr="teacher@muni.cz"></td>
                <td><span id="span_from_adr_123">Prof. Novák</span></td>
                <td id="read_link_123"><a href="#">Homework Assignment</a></td>
                <td></td><td></td>
                <td>2024-11-15 10:30</td>
                <td>2.5 KB</td>
            </tr>
            <tr id="mail_124" class="">
                <td id="from_id_124" data-from_adr="student@muni.cz"></td>
                <td><span id="span_from_adr_124">Jan Student</span></td>
                <td id="read_link_124"><a href="#">Question about lecture</a></td>
                <td></td><td></td>
                <td>2024-11-14 14:00</td>
                <td>1.2 KB</td>
            </tr>
            </table>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_email_read_page(respx_mock: respx.MockRouter) -> None:
    """Mock email read AJAX response."""
    respx_mock.post("/auth/mail/mail_ajax").mock(
        return_value=Response(
            200,
            text='''<ajax>
            <html><![CDATA[
            <div class="mailHeaders">
            From: Prof. Novák &lt;teacher@muni.cz&gt; (add to contacts)
            To: student@muni.cz
            Date: 2024-11-15 10:30
            Subject: Homework Assignment
            </div>
            <div class="mB_zprava">
            Please submit your homework by Friday.
            </div>
            <a id="download_1" href="/auth/mail/download?mail=123&attach=1">assignment.pdf</a>
            </html>
            ]]></html>
            </ajax>''',
        )
    )


@pytest.fixture
def mock_grades_page(respx_mock: respx.MockRouter) -> None:
    """Mock grades/notebooks page."""
    respx_mock.get("/auth/student/poznamkove_bloky").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table>
            <tr><td>IB111</td><td>5</td><td>Z</td><td>Evaluation: A</td></tr>
            <tr><td>PB071</td><td>4</td><td>Z</td><td>Evaluation: B</td></tr>
            </table>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_notices_page(respx_mock: respx.MockRouter) -> None:
    """Mock student notices page."""
    respx_mock.get("/auth/student/nastenka").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <div class="zprava">
                <h3>Important: Registration opens tomorrow</h3>
                <p>Course registration for spring semester starts at 8:00 AM.</p>
            </div>
            <div class="prispevek">
                <h4>New study materials for IB111</h4>
                <p>Slides for week 5 uploaded.</p>
            </div>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_search_page(respx_mock: respx.MockRouter) -> None:
    """Mock IS MU search page."""
    respx_mock.get("/auth/vyhledavani/").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <li class="vysledek"><a href="/course/fi/autumn2026/IB111">IB111 - Intro to CS</a></li>
            <li class="vysledek"><a href="/predmet/PV281">PV281 - Functional Programming</a></li>
            <li class="vysledek"><a href="/lide/123456">Jan Novák</a></li>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_materials_page(respx_mock: respx.MockRouter) -> None:
    """Mock study materials page."""
    respx_mock.get("/auth/dok/rfmgr.pl").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table>
            <tr><td><a href="/el/fi/podzim2026/IB111/um/slides_week1.pdf">slides_week1.pdf</a></td></tr>
            <tr><td><a href="/el/fi/podzim2026/IB111/um/assignments/">assignments/</a></td></tr>
            </table>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_homework_vault_page(respx_mock: respx.MockRouter) -> None:
    """Mock homework vault page."""
    respx_mock.get("/auth/el/fi/podzim2026/IB111/ode/").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <div id="app_content">
            <a href="/auth/el/fi/podzim2026/IB111/ode/hw1/">Homework 1</a>
            <a href="/auth/el/fi/podzim2026/IB111/ode/hw2/">Homework 2</a>
            </div>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_interactive_syllabus_page(respx_mock: respx.MockRouter) -> None:
    """Mock interactive syllabus page."""
    respx_mock.get("/auth/el/fi/current/IB111/index.qrich").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <div class="osnova">
            <h2>Week 1: Introduction</h2>
            <a href="/el/fi/podzim2026/IB111/um/slides_week1.pdf">Slides</a>
            </div>
            <div class="blok">
            <h3>Week 2: Variables</h3>
            <a href="/el/fi/podzim2026/IB111/um/slides_week2.pdf">Slides</a>
            </div>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_registration_timeline_page(respx_mock: respx.MockRouter) -> None:
    """Mock registration timeline page."""
    respx_mock.get("/auth/student/zapis").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <div class="rpa-obdobi-posun-info">Student credit standing: 120, registration shift: 0</div>
            <div class="rpa-obdobi-pruh">
                <div class="rpa-obdobi-fakulta">Faculty of Informatics</div>
                <div class="rpa-obdobi-registrace">2024-11-01 08:00 - 2024-11-15</div>
                <div class="rpa-obdobi-zapis">2024-11-16 - 2024-11-30</div>
                <div class="rpa-obdobi-zmeny">2024-12-01 - 2024-12-15</div>
            </div>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_study_progress_page(respx_mock: respx.MockRouter) -> None:
    """Mock study progress check page."""
    respx_mock.get("/auth/student/moje_kontrola_studia").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <form action="/auth/student/moje_kontrola_studia" method="post">
            <input name="studium" value="123456" />
            <input name="sabprokon_tl" value="Check my studies" />
            </form>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_study_progress_result_page(respx_mock: respx.MockRouter) -> None:
    """Mock study progress check result page."""
    respx_mock.post("/auth/student/moje_kontrola_studia").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <p>The courses completed are marked green.</p>
            <p>Povinné předměty (FI)</p>
            <p><font color="green">o </font><a href="/course/fi/autumn2026/IB111">IB111</a> Introduction to CS<br></p>
            <p><font color="red">x </font><a href="/course/fi/autumn2026/PB071">PB071</a> Math<br></p>
            <p>? <a href="/course/fi/autumn2026/PV281">PV281</a> Functional Programming<br></p>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_credit_summary_page(respx_mock: respx.MockRouter) -> None:
    """Mock credit summary page."""
    respx_mock.get("/auth/student/moje_znamky").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <tr><td><span class="table_obdobi_nadpis">Autumn 2024</span></td></tr>
            <tr><td>IB111</td><td>5</td><td>Z</td><td>Evaluation: A</td></tr>
            <tr><td>PB071</td><td>4</td><td>Z</td><td>Evaluation: B</td></tr>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_exam_dates_page(respx_mock: respx.MockRouter) -> None:
    """Mock exam dates page."""
    respx_mock.get("/auth/student/prihl_na_zkousky").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table class="data1">
            <tr><td>IB111 - Introduction to CS</td></tr>
            <tr><td colspan="2"><b>2024-12-15 09:00, Room A112</b> reservations: 5, max. 30 open for reservations from 2024-11-01</td></tr>
            </table>
            <a href="/auth/student/prihl_na_zkousky?predmet=123&serie=456">IB111 - Final Exam</a>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_discussion_page(respx_mock: respx.MockRouter) -> None:
    """Mock course discussion forum page."""
    respx_mock.get("/auth/el/fi/current/IB111/diskuse/").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table>
            <tr><td><a href="/auth/el/fi/podzim2026/IB111/diskuse/tema/1/">Question about assignment</a></td><td>Jan Student</td><td>2024-11-10</td><td>5</td></tr>
            <tr><td><a href="/auth/el/fi/podzim2026/IB111/diskuse/tema/2/">Exam date clarification</a></td><td>Prof. Novák</td><td>2024-11-12</td><td>3</td></tr>
            </table>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_ropot_page(respx_mock: respx.MockRouter) -> None:
    """Mock ROPOT page."""
    respx_mock.get("/auth/el/fi/current/IB111/ropoty/").mock(
        return_value=Response(
            200,
            text="""
            <html><body>
            <table>
            <tr><td><a href="/auth/el/fi/podzim2026/IB111/ropoty/start/1/">Quiz 1: Basics</a></td><td>Week 1-2</td><td>2024-11-20</td><td>3</td></tr>
            <tr><td><a href="/auth/el/fi/podzim2026/IB111/ropoty/start/2/">Quiz 2: Loops</a></td><td>Week 3-4</td><td>2024-11-27</td><td>3</td></tr>
            </table>
            </body></html>
            """,
        )
    )


@pytest.fixture
def mock_503_then_200(respx_mock: respx.MockRouter) -> None:
    """Mock a 503 response followed by success (for retry testing)."""
    call_count = {"count": 0}
    
    def handler(request):
        call_count["count"] += 1
        if call_count["count"] == 1:
            return Response(503, text="Service Unavailable")
        return Response(200, text='<html><body><div id="identita">Test Student, 123456</div></body></html>')
    
    respx_mock.get("/auth/student/?lang=en").mock(side_effect=handler)


@pytest.fixture
def mock_pdf_content(respx_mock: respx.MockRouter) -> None:
    """Mock a PDF file response."""
    import io

    import pypdf
    
    # Create a simple PDF in memory
    writer = pypdf.PdfWriter()
    page = pypdf.PageObject.create_blank_page(width=612, height=792)
    writer.add_page(page)
    # We can't easily add text to a blank page without a more complex setup,
    # so we'll just return a minimal PDF that pypdf can read
    buffer = io.BytesIO()
    writer.write(buffer)
    pdf_bytes = buffer.getvalue()
    
    respx_mock.get("/el/fi/podzim2026/IB111/um/slides_week1.pdf").mock(
        return_value=Response(
            200,
            content=pdf_bytes,
            headers={"content-type": "application/pdf"},
        )
    )


# --- Client Fixtures ---

@pytest.fixture
async def client(isolate_config_dir: Path, clean_env: None) -> ISMuniClient:
    """Create an ISMuniClient instance with isolated config."""
    client = ISMuniClient()
    yield client
    await client.aclose()


@pytest.fixture
async def authenticated_client(client: ISMuniClient, mock_authenticated_student_page: None) -> ISMuniClient:
    """Create a client with mocked authentication."""
    # The mock_authenticated_student_page fixture sets up the page
    # We just need to ensure cookies are "loaded"
    client._session.cookies.update({
        "__Host-issession": "test_session_cookie",
        "__Host-iscreds": "test_creds_cookie",
    })
    return client


# --- Helper Fixtures ---

@pytest.fixture
def sample_cookies() -> dict[str, str]:
    """Sample valid cookies for testing."""
    return {
        "__Host-issession": "abc123session",
        "__Host-iscreds": "xyz789creds",
    }


@pytest.fixture
def sample_config(sample_cookies: dict[str, str]) -> ClientConfig:
    """Sample ClientConfig for testing."""
    return ClientConfig(
        cookies=sample_cookies,
        scopes=ScopesConfig(enabled=["read", "mail_read", "mail_send"]),
    )


# --- Async Test Configuration ---

@pytest.fixture(scope="session")
def event_loop():
    """Create an event loop for the test session."""
    import asyncio
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# Mark all tests as asyncio by default
pytestmark = pytest.mark.asyncio
