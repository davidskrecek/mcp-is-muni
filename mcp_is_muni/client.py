"""
IS MU (Masaryk University Information System) Async HTTP Client
Provides high-level methods to fetch and parse student agendas, courses,
study materials, syllabi, timetables, and homework vaults from is.muni.cz.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, cast, Optional

import httpx
from bs4 import BeautifulSoup

from .config import (
    BASE_URL,
    CONFIG_DIR,
    CONFIG_FILE,
    ClientConfig,
    ScopesConfig,
    get_config_dir,
    load_config,
    parse_cookie_input,
    save_config,
)
from .exceptions import (
    ISMuniAuthError,
    ISMuniNetworkError,
    ISMuniNotFoundError,
)
from .modules import CoursesModule, MailModule, MaterialsModule, StudyModule

logger = logging.getLogger("mcp_is_muni.client")

# Re-export for backwards compatibility
__all__ = [
    "ISMuniClient",
    "CONFIG_DIR",
    "CONFIG_FILE",
    "BASE_URL",
    "get_config_dir",
    "parse_cookie_input",
    "load_config",
    "save_config",
    "ScopesConfig",
    "ClientConfig",
]


class AsyncRateLimiter:
    """Lightweight async rate limiter using token bucket algorithm."""

    def __init__(self, rate: float = 8.0, burst: int = 8):
        """
        Initialize rate limiter.

        Args:
            rate: Requests per second (sustained rate)
            burst: Maximum burst size
        """
        self.rate = rate
        self.burst = burst
        self._tokens = float(burst)
        self._last_update = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Acquire a token, waiting if necessary."""
        async with self._lock:
            now = asyncio.get_event_loop().time()
            elapsed = now - self._last_update if self._last_update else 0
            self._tokens = min(self.burst, self._tokens + elapsed * self.rate)
            self._last_update = now

            if self._tokens >= 1.0:
                self._tokens -= 1.0
                return

            # Need to wait for token
            wait_time = (1.0 - self._tokens) / self.rate
            self._tokens = 0.0

        await asyncio.sleep(wait_time)


class ISMuniClient:
    """
    Async client for Masaryk University Information System (IS MU).

    Uses httpx.AsyncClient with connection pooling, explicit timeouts,
    async exponential backoff, and rate limiting.
    """

    def __init__(
        self,
        cookies: dict[str, str] | None = None,
        config: ClientConfig | None = None,
        *,
        timeout: float = 30.0,
        max_connections: int = 10,
        rate_limit: float = 8.0,
        rate_burst: int = 8,
    ):
        """
        Initialize the IS MU client.

        Args:
            cookies: Optional initial cookies dict
            config: Optional ClientConfig (loads from disk/env if not provided)
            timeout: Request timeout in seconds
            max_connections: Maximum concurrent connections
            rate_limit: Sustained requests per second
            rate_burst: Maximum burst requests
        """
        self._config = config or load_config()
        self._cookies_loaded = False
        self._rate_limiter = AsyncRateLimiter(rate=rate_limit, burst=rate_burst)
        self._last_update = None

        # HTTP client configuration
        limits = httpx.Limits(max_connections=max_connections, max_keepalive_connections=5)
        timeout_config = httpx.Timeout(timeout, connect=10.0)

        self._session = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9,cs;q=0.8",
            },
            follow_redirects=True,
            timeout=timeout_config,
            limits=limits,
        )

        # Load cookies
        initial_cookies = cookies or self._config.cookies
        if initial_cookies:
            self._session.cookies.update(initial_cookies)
            self._cookies_loaded = True
            self._config.cookies.update(initial_cookies)

        # Initialize modules
        self.courses = CoursesModule(self)
        self.materials = MaterialsModule(self)
        self.study = StudyModule(self)
        self.mail = MailModule(self)

    @property
    def _cookies_loaded(self) -> bool:
        # Check if any cookies are set in the jar
        return bool(self._session.cookies.jar)

    @_cookies_loaded.setter
    def _cookies_loaded(self, value: bool) -> None:
        # This is a dummy setter to maintain compatibility with modules
        # The actual state is tracked via session cookies
        pass

    async def _request_with_retry(
        self,
        method: str,
        url: str,
        *,
        max_attempts: int = 4,
        **kwargs: Any,
    ) -> httpx.Response:
        """Execute HTTP request with exponential backoff retry."""
        last_exception = None

        for attempt in range(max_attempts):
            try:
                await self._rate_limiter.acquire()
                resp = await self._session.request(method, url, **cast(dict[str, Any], kwargs))

                # Check for rate limiting
                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After")
                    wait_time = float(retry_after) if retry_after else 2.0 * (attempt + 1)
                    logger.warning(f"Rate limited, waiting {wait_time}s")
                    await asyncio.sleep(wait_time)
                    continue

                # Check for auth redirects
                if (
                    "muni.islogin.cz" in str(resp.url)
                    or "/login" in str(resp.url)
                    or resp.status_code in (401, 403)
                ) and resp.status_code in (401, 403):
                    raise ISMuniAuthError(
                        "Authentication required",
                        status_code=resp.status_code,
                        url=str(resp.url),
                    )

                return resp

            except (httpx.RemoteProtocolError, httpx.ReadTimeout, httpx.ConnectError, httpx.WriteTimeout) as e:
                last_exception = e
                if attempt == max_attempts - 1:
                    raise ISMuniNetworkError(f"Network error after {max_attempts} attempts: {e}") from e
                wait_time = 0.4 * (attempt + 1)
                logger.debug(f"Request failed (attempt {attempt + 1}/{max_attempts}), retrying in {wait_time}s: {e}")
                await asyncio.sleep(wait_time)

            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise ISMuniNotFoundError(f"Resource not found: {url}", status_code=404, url=str(e.response.url)) from e
                elif e.response.status_code in (401, 403):
                    raise ISMuniAuthError(f"Authentication failed: {e}", status_code=e.response.status_code) from e
                elif e.response.status_code == 429:
                    # Handled above
                    continue
                raise ISMuniNetworkError(f"HTTP error: {e}", status_code=e.response.status_code) from e

        raise ISMuniNetworkError(f"Max retries exceeded: {last_exception}") from last_exception

    async def _get(self, url: str, **kwargs: Any) -> httpx.Response:
        """Execute GET request."""
        return await self._request_with_retry("GET", url, **cast(dict[str, Any], kwargs))

    async def _post(self, url: str, **kwargs: Any) -> httpx.Response:
        """Execute POST request."""
        return await self._request_with_retry("POST", url, **cast(dict[str, Any], kwargs))

    # --- Cookie / Config Management ---

    def parse_cookie_input(self, cookie_input: str) -> dict[str, str]:
        """Parse cookie string, JSON array, or plain cookie header into a dict."""
        return parse_cookie_input(cookie_input)

    def load_stored_credentials(self) -> bool:
        """Load session credentials from config (sync, for backwards compat)."""
        if self._config.cookies:
            self._session.cookies.update(self._config.cookies)
            self._cookies_loaded = True
            return True
        return False

    async def load_credentials_async(self) -> bool:
        """Load session credentials from config (async version)."""
        config = load_config()
        if config.cookies:
            self._session.cookies.update(config.cookies)
            self._config.cookies.update(config.cookies)
            self._cookies_loaded = True
            return True
        return False

    def save_credentials(self, cookies: dict[str, str]) -> None:
        """Save cookies to config file and update session."""
        self._config.cookies.update(cookies)
        self._session.cookies.update(cookies)
        self._cookies_loaded = True
        save_config(self._config)

    async def save_credentials_async(self, cookies: dict[str, str]) -> None:
        """Save cookies to config file and update session (async version)."""
        self.save_credentials(cookies)

    def get_scopes(self) -> ScopesConfig:
        """Get current scopes configuration."""
        return self._config.scopes

    def set_scopes(self, scopes: ScopesConfig) -> None:
        """Update scopes configuration."""
        self._config.scopes = scopes
        save_config(self._config)

    def require_scope(self, scope: str) -> None:
        """Check if a scope is enabled, raise if not."""
        self._config.scopes.require_scope(scope)

    # --- Authentication ---

    async def check_auth_status(self) -> dict[str, Any]:
        """
        Verify if the client is authenticated with IS MU.
        Returns student identity info if valid, or instructions if unauthenticated.
        """
        try:
            resp = await self._get("/auth/student/?lang=en")
            final_url = str(resp.url)

            if "muni.islogin.cz" in final_url or "/login" in final_url or resp.status_code in (401, 403):
                return {
                    "authenticated": False,
                    "message": (
                        "Not authenticated with IS MU. Session cookie is missing or expired. "
                        "Provide cookies using `set_session_cookies` or the `mcp-is-muni-auth` CLI."
                    ),
                    "redirect_url": final_url,
                }

            soup = BeautifulSoup(resp.text, "lxml")

            student_name = ""
            uco = ""

            # Parse student name and UCO from the identita header
            # Format: "Name, UCO" e.g. "Jan Novák, 123456"
            user_elem = soup.find(id="identita") or soup.find("div", class_="identita") or soup.find(class_="user-info")
            if user_elem:
                text = user_elem.get_text(" ", strip=True)
                # Try to extract name and UCO from "Name, UCO" format
                if "," in text:
                    name_part, uco_part = text.split(",", 1)
                    student_name = name_part.strip()
                    # Extract UCO: 5-7 digit number, possibly surrounded by whitespace
                    uco_match = re.search(r"\b(\d{5,7})\b", uco_part.strip())
                    if uco_match:
                        uco = uco_match.group(1)
                else:
                    # Fallback: extract first 5-7 digit number from entire text
                    uco_match = re.search(r"\b(\d{5,7})\b", text)
                    if uco_match:
                        uco = uco_match.group(1)

            if not student_name:
                h1 = soup.find("h1")
                if h1:
                    student_name = h1.get_text(strip=True)

            # Current semester selection
            sem_elem = soup.find("select", attrs={"name": "obdobi"}) or soup.find(id="obdobi")
            selected_opt = sem_elem.find("option", selected=True) if sem_elem else None
            current_semester = selected_opt.get_text(strip=True) if selected_opt else "Current"

            return {
                "authenticated": True,
                "student_name": student_name,
                "uco": uco,
                "current_semester": current_semester,
                "url": final_url,
            }
        except ISMuniAuthError:
            return {
                "authenticated": False,
                "message": "Authentication required. Session cookie is missing or expired.",
            }
        except Exception as e:
            logger.exception("Auth status check failed")
            return {
                "authenticated": False,
                "error": str(e),
                "message": "Failed to connect to https://is.muni.cz",
            }

    # --- Lifecycle ---

    async def aclose(self) -> None:
        """Close the HTTP client session."""
        await self._session.aclose()

    async def __aenter__(self) -> ISMuniClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object | None,
    ) -> None:
        await self.aclose()

    # --- Backwards compatibility (sync wrappers) ---

    def _get_sync(self, url: str, **kwargs: object) -> httpx.Response:
        """Sync wrapper for _get (for backwards compat)."""
        return asyncio.run(self._get(url, **kwargs))

    def _post_sync(self, url: str, **kwargs: object) -> httpx.Response:
        """Sync wrapper for _post (for backwards compat)."""
        return asyncio.run(self._post(url, **kwargs))

    # Delegate to modules for backwards compat
    def get_enrolled_courses(self, semester: str = "") -> list[dict[str, Any]]:
        return asyncio.run(self.courses.get_enrolled_courses(semester))

    def get_course_details(self, course_code: str, faculty: str = "", semester: str = "") -> dict[str, Any]:
        return asyncio.run(self.courses.get_course_details(course_code, faculty, semester))

    def list_study_materials(self, course_code: str, folder_path: str = "") -> dict[str, Any]:
        return asyncio.run(self.materials.list_study_materials(course_code, folder_path))

    def read_study_material(self, url: str, max_pages: int = 15, max_chars: int = 25000) -> dict[str, Any]:
        return asyncio.run(self.materials.read_study_material(url, max_pages, max_chars))

    def get_interactive_syllabus(self, course_code: str, faculty: str = "", semester: str = "") -> dict[str, Any]:
        return asyncio.run(self.courses.get_interactive_syllabus(course_code, faculty, semester))

    def get_homework_vaults(self, course_code: str, semester: str = "podzim2026", faculty: str = "fi") -> list[dict[str, Any]]:
        return asyncio.run(self.materials.get_homework_vaults(course_code, semester, faculty))

    def submit_homework_file(
        self,
        vault_url_or_path: str,
        file_path: str,
        display_name: str = "",
        description: str = "",
        overwrite: bool = True,
    ) -> dict[str, Any]:
        return asyncio.run(self.materials.submit_homework_file(
            vault_url_or_path, file_path, display_name, description, overwrite
        ))

    def get_timetable(self) -> list[dict[str, Any]]:
        return asyncio.run(self.study.get_timetable())

    def get_grades_and_notebooks(self, course_code: str = "") -> list[dict[str, Any]]:
        return asyncio.run(self.study.get_grades_and_notebooks(course_code))

    def get_student_notices(self, limit: int = 10) -> list[dict[str, Any]]:
        return asyncio.run(self.study.get_student_notices(limit))

    def search_is(self, query: str) -> list[dict[str, Any]]:
        return asyncio.run(self.study.search_is(query))

    def get_study_progress_check(self, study_id: str = "") -> dict[str, Any]:
        return asyncio.run(self.study.get_study_progress_check(study_id))

    def get_study_credit_summary(self, study_id: str = "") -> dict[str, Any]:
        return asyncio.run(self.study.get_study_credit_summary(study_id))

    def get_registration_timeline(self, term_id: str = "10383") -> dict[str, Any]:
        return asyncio.run(self.courses.get_registration_timeline(term_id))

    def browse_course_catalogue(self, query: str, faculty: str = "", limit: int = 25) -> list[dict[str, Any]]:
        return asyncio.run(self.courses.browse_course_catalogue(query, faculty, limit))

    def get_exam_dates(self, term_id: str = "", study_id: str = "") -> dict[str, Any]:
        return asyncio.run(self.study.get_exam_dates(term_id, study_id))

    def get_student_emails(self, folder: str = "inbox", limit: int = 25) -> dict[str, Any]:
        return asyncio.run(self.mail.get_student_emails(folder, limit))

    def read_email_message(self, mail_id: str) -> dict[str, Any]:
        return asyncio.run(self.mail.read_email_message(mail_id))

    def send_student_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: str = "",
        bcc: str = "",
        attachment_path: str = "",
    ) -> dict[str, Any]:
        return asyncio.run(self.mail.send_student_email(to, subject, body, cc, bcc, attachment_path))


