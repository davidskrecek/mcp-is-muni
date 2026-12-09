"""
Course-related functionality for IS MU client.
Handles enrolled courses, course details, syllabus, catalogue, and registration timeline.
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..config import BASE_URL
from ..exceptions import (
    ISMuniAuthError,
    ISMuniNotFoundError,
    ISMuniPermissionError,
)

if TYPE_CHECKING:
    from ..client import ISMuniClient


logger = logging.getLogger("mcp_is_muni.modules.courses")


def _get_attr_str(tag: Tag, attr: str) -> str:
    """Safely get a string attribute from a BeautifulSoup Tag."""
    val = tag.get(attr, "")
    if isinstance(val, list):
        return val[0] if val else ""
    return str(val)


class CoursesModule:
    """Module for course-related operations."""

    def __init__(self, client: ISMuniClient):
        self.client = client

    async def get_enrolled_courses(self, semester: str = "") -> list[dict[str, Any]]:
        """
        Scrape enrolled courses for the student from /auth/student/?lang=en.
        """
        url = "/auth/student/?lang=en"
        if semester:
            url += f"&obdobi={quote(semester)}"

        resp = await self.client._get(url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniAuthError("Authentication required. Set active IS MU session cookie.")

        soup = BeautifulSoup(resp.text, "lxml")
        courses: list[dict[str, Any]] = []
        seen_codes = set()

        course_links = soup.find_all("a", href=re.compile(r"/auth/predmet[y]?/|#"))

        for a in course_links:
            a_tag = cast(Tag, a)
            text = a_tag.get_text(" ", strip=True)
            href = _get_attr_str(a_tag, "href")

            code_match = re.search(r"\b([A-Z0-9]{2,8}[a-z]?)\b", text)
            if not code_match:
                code_match = re.search(r"/([A-Za-z0-9_]{3,10})\??", href)
            if not code_match:
                continue

            course_code = code_match.group(1).upper()
            if course_code in seen_codes or len(course_code) < 3 or course_code in ("PREDMET", "STUDENT", "PREDMETY", "COURSES"):
                continue
            seen_codes.add(course_code)

            container = a_tag.find_parent(["div", "li", "tr", "p"])
            context_text = container.get_text(" ", strip=True) if container else text

            materials_link = ""
            mat_a = container.find("a", href=re.compile(r"rfmgr\.pl|/um/|/el/")) if container else None
            if mat_a:
                mat_a_tag = cast(Tag, mat_a)
                materials_link = urljoin(BASE_URL, _get_attr_str(mat_a_tag, "href"))

            syllabus_link = ""
            syl_a = container.find("a", href=re.compile(r"index\.qrich|osnova")) if container else None
            if syl_a:
                syl_a_tag = cast(Tag, syl_a)
                syllabus_link = urljoin(BASE_URL, _get_attr_str(syl_a_tag, "href"))

            vault_link = ""
            v_a = container.find("a", href=re.compile(r"odevzdavarny")) if container else None
            if v_a:
                v_a_tag = cast(Tag, v_a)
                vault_link = urljoin(BASE_URL, _get_attr_str(v_a_tag, "href"))

            course_url = urljoin(BASE_URL, href) if href != "#" else f"/predmety/predmet?kod={course_code}&lang=en"

            courses.append({
                "code": course_code,
                "name": text,
                "course_url": course_url,
                "summary": context_text,
                "materials_url": materials_link,
                "interactive_syllabus_url": syllabus_link,
                "homework_vault_url": vault_link,
            })

        return courses

    async def get_course_details(self, course_code: str, faculty: str = "", semester: str = "") -> dict[str, Any]:
        """
        Fetch full course syllabus, timetable, teachers, and completion requirements.
        """
        course_code = course_code.strip().upper()
        urls_to_try = []

        if faculty and semester:
            urls_to_try.append(f"/auth/predmet/{faculty.lower()}/{semester}/{course_code}?lang=en")
            urls_to_try.append(f"/course/{faculty.lower()}/{semester}/{course_code}?lang=en")

        urls_to_try.append(f"/auth/predmety/predmet?kod={course_code}&lang=en")
        urls_to_try.append(f"/predmety/predmet?kod={course_code}&lang=en")

        soup = None
        target_url = ""
        for u in urls_to_try:
            try:
                resp = await self.client._get(u)
                if resp.status_code == 200 and "muni.islogin.cz" not in str(resp.url):
                    s = BeautifulSoup(resp.text, "lxml")
                    title_elem = s.find("h1") or s.find("title")
                    if title_elem and course_code in title_elem.get_text():
                        soup = s
                        target_url = str(resp.url)
                        break
            except Exception:
                continue

        if not soup:
            search_resp = await self.client._get(f"/auth/vyhledavani/?search={course_code}&lang=en")
            s = BeautifulSoup(search_resp.text, "lxml")
            found_a = s.find("a", href=re.compile(rf"/predmet.*/{course_code}|/course/.*/{course_code}", re.IGNORECASE))
            if found_a:
                found_a_tag = cast(Tag, found_a)
                resp = await self.client._get(_get_attr_str(found_a_tag, "href"))
                soup = BeautifulSoup(resp.text, "lxml")
                target_url = str(resp.url)

        if not soup:
            raise ISMuniNotFoundError(f"Course {course_code} not found.")

        h1_elem = soup.find("h1")
        title = h1_elem.get_text(strip=True) if h1_elem else course_code
        course_info: dict[str, Any] = {
            "code": course_code,
            "title": title,
            "url": target_url,
            "attributes": {},
            "sections": {},
        }

        for dt in soup.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            key = dt.get_text(" ", strip=True).rstrip(":")
            val = dd.get_text(" ", strip=True) if dd else ""
            if key and val:
                course_info["attributes"][key] = val

        for h in soup.find_all(["h2", "h3"]):
            header_text = h.get_text(" ", strip=True)
            if not header_text or header_text in ("Navigation", "Other applications"):
                continue

            content_parts = []
            curr = h.find_next_sibling()
            while curr and curr.name not in ["h2", "h3"]:
                text = curr.get_text("\n", strip=True)
                if text:
                    content_parts.append(text)
                curr = curr.find_next_sibling()

            if content_parts:
                course_info["sections"][header_text] = "\n\n".join(content_parts)

        return course_info

    async def get_interactive_syllabus(self, course_code: str, faculty: str = "", semester: str = "") -> dict[str, Any]:
        """
        Fetch interactive syllabus (interaktivní osnova) week-by-week topic breakdown.
        """
        course_code = course_code.strip().upper()
        syllabus_url = f"/auth/el/fi/current/{course_code}/index.qrich?lang=en"

        try:
            courses = await self.get_enrolled_courses()
            matched = next((c for c in courses if c["code"] == course_code), None)
            if matched and matched.get("interactive_syllabus_url"):
                syllabus_url = matched["interactive_syllabus_url"]
            elif faculty and semester:
                syllabus_url = f"/auth/el/{faculty.lower()}/{semester}/{course_code}/index.qrich?lang=en"
        except Exception:
            pass

        resp = await self.client._get(syllabus_url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for interactive syllabus.")

        soup = BeautifulSoup(resp.text, "lxml")
        weeks_or_topics: list[dict[str, Any]] = []

        blocks = soup.find_all(class_=re.compile(r"osnov|blok|tyden|week", re.IGNORECASE))
        if not blocks:
            blocks = soup.find_all(["h2", "h3"])

        for b in blocks:
            b_tag = cast(Tag, b)
            title = b_tag.get_text(" ", strip=True)
            if not title:
                continue
            links = []
            for a in b_tag.find_all("a", href=True):
                a_tag = cast(Tag, a)
                links.append({"text": a_tag.get_text(strip=True), "url": urljoin(str(resp.url), _get_attr_str(a_tag, "href"))})
            weeks_or_topics.append({
                "title": title,
                "links": links,
            })

        body_text = soup.get_text("\n", strip=True)
        return {
            "course_code": course_code,
            "syllabus_url": str(resp.url),
            "topics": weeks_or_topics,
            "full_content_preview": body_text[:8000],
        }

    async def get_registration_timeline(self, term_id: str = "10383") -> dict[str, Any]:
        """
        Retrieve course registration waves, enrolment periods, and change periods across all faculties.
        """
        study_id = await self._discover_study_id()
        url = f"/auth/student/zapis?obdobi={term_id};studium={study_id};lang=en"
        resp = await self.client._get(url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniAuthError("Authentication required for registration timeline.")

        soup = BeautifulSoup(resp.text, "lxml")
        posun_elem = soup.find(class_="rpa-obdobi-posun-info")
        student_info = posun_elem.get_text(" | ", strip=True) if posun_elem else ""

        faculties: list[dict[str, str]] = []
        for row in soup.find_all(class_=re.compile(r"rpa-obdobi-pruh", re.I)):
            fac_elem = row.find(class_=re.compile(r"rpa-obdobi-fakulta", re.I))
            if not fac_elem:
                continue
            fac_name = fac_elem.get_text(strip=True)

            reg_el = row.find(class_=re.compile(r"rpa-obdobi-registrace", re.I))
            zap_el = row.find(class_=re.compile(r"rpa-obdobi-zapis", re.I))
            zme_el = row.find(class_=re.compile(r"rpa-obdobi-zmeny", re.I))

            faculties.append({
                "faculty": fac_name,
                "registration": reg_el.get_text(" ", strip=True) if reg_el else "",
                "enrolment": zap_el.get_text(" ", strip=True) if zap_el else "",
                "changes": zme_el.get_text(" ", strip=True) if zme_el else "",
            })

        return {
            "term_id": term_id,
            "student_credit_status": student_info,
            "faculties": faculties,
        }

    async def _discover_study_id(self) -> str:
        """Find active study ID from student portal."""
        r = await self.client._get("/auth/student/?lang=en")
        m = re.search(r"studium=(\d+)", r.text)
        return m.group(1) if m else ""

    async def browse_course_catalogue(self, query: str, faculty: str = "", limit: int = 25) -> list[dict[str, Any]]:
        """
        Search and discover elective/selective courses across all university faculties.
        """
        q = f"{query} {faculty}".strip()
        results = self.client.search_is(q)
        return results[:limit]

    async def get_course_discussions(self, course_code: str, faculty: str = "", semester: str = "") -> list[dict[str, Any]]:
        """
        Fetch course discussion forum threads from IS MU.
        Typically found at /auth/el/{faculty}/{semester}/{course_code}/diskuse/ or similar.
        """
        course_code = course_code.strip().upper()
        
        # Try to find discussion URL from enrolled courses
        discussion_url = ""
        try:
            courses = await self.get_enrolled_courses()
            matched = next((c for c in courses if c["code"] == course_code), None)
            if matched:
                # Look for discussion link in course page
                course_resp = await self.client._get(matched["course_url"])
                course_soup = BeautifulSoup(course_resp.text, "lxml")
                disc_link = course_soup.find("a", href=re.compile(r"diskuse|forum|diskuze", re.I))
                if disc_link:
                    disc_link_tag = cast(Tag, disc_link)
                    discussion_url = urljoin(BASE_URL, _get_attr_str(disc_link_tag, "href"))
        except Exception:
            pass
        
        # Fallback URLs to try
        if not discussion_url:
            urls_to_try = []
            if faculty and semester:
                urls_to_try.append(f"/auth/el/{faculty.lower()}/{semester}/{course_code}/diskuse/?lang=en")
                urls_to_try.append(f"/auth/el/{faculty.lower()}/{semester}/{course_code}/forum/?lang=en")
            urls_to_try.append(f"/auth/el/fi/current/{course_code}/diskuse/?lang=en")
            urls_to_try.append(f"/predmety/{course_code}/diskuse/?lang=en")
            
            for u in urls_to_try:
                try:
                    resp = await self.client._get(u)
                    if resp.status_code == 200 and "login" not in str(resp.url):
                        discussion_url = str(resp.url)
                        break
                except Exception:
                    continue
        
        if not discussion_url:
            return [{"error": "Discussion forum not found for this course."}]
        
        resp = await self.client._get(discussion_url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for course discussions.")
        
        soup = BeautifulSoup(resp.text, "lxml")
        threads: list[dict[str, Any]] = []
        
        # Parse discussion threads - structure varies
        for row in soup.find_all("tr"):
            cells = row.find_all(["td", "th"])
            if len(cells) < 2:
                continue
            
            # Look for thread title link
            title_link = row.find("a", href=re.compile(r"diskuse|forum|thread|tema", re.I))
            if not title_link:
                title_link = row.find("a", href=True)
            
            if title_link:
                title_link_tag = cast(Tag, title_link)
                thread_title = title_link_tag.get_text(strip=True)
                thread_url = urljoin(str(resp.url), _get_attr_str(title_link_tag, "href"))
                
                # Get other info from row
                author = ""
                date = ""
                replies = ""
                
                for i, cell in enumerate(cells):
                    text = cell.get_text(" ", strip=True)
                    if i == 1 and not author:
                        author = text
                    elif i == 2 and not date:
                        date = text
                    elif i == 3 and not replies:
                        replies = text
                
                threads.append({
                    "title": thread_title,
                    "url": thread_url,
                    "author": author,
                    "date": date,
                    "replies": replies,
                })
        
        return threads

    async def get_course_ropots(self, course_code: str, faculty: str = "", semester: str = "") -> list[dict[str, Any]]:
        """
        Fetch ROPOTs (interactive tests / quizzes) list for a course.
        Typically found at /auth/el/{faculty}/{semester}/{course_code}/ropoty/ or similar.
        """
        course_code = course_code.strip().upper()
        
        ropot_url = ""
        try:
            courses = await self.get_enrolled_courses()
            matched = next((c for c in courses if c["code"] == course_code), None)
            if matched:
                course_resp = await self.client._get(matched["course_url"])
                course_soup = BeautifulSoup(course_resp.text, "lxml")
                ropot_link = course_soup.find("a", href=re.compile(r"ropot|testy|quiz", re.I))
                if ropot_link:
                    ropot_link_tag = cast(Tag, ropot_link)
                    ropot_url = urljoin(BASE_URL, _get_attr_str(ropot_link_tag, "href"))
        except Exception:
            pass
        
        if not ropot_url:
            urls_to_try = []
            if faculty and semester:
                urls_to_try.append(f"/auth/el/{faculty.lower()}/{semester}/{course_code}/ropoty/?lang=en")
                urls_to_try.append(f"/auth/el/{faculty.lower()}/{semester}/{course_code}/testy/?lang=en")
            urls_to_try.append(f"/auth/el/fi/current/{course_code}/ropoty/?lang=en")
            urls_to_try.append(f"/predmety/{course_code}/ropoty/?lang=en")
            
            for u in urls_to_try:
                try:
                    resp = await self.client._get(u)
                    if resp.status_code == 200 and "login" not in str(resp.url):
                        ropot_url = str(resp.url)
                        break
                except Exception:
                    continue
        
        if not ropot_url:
            return [{"error": "ROPOTs not found for this course."}]
        
        resp = await self.client._get(ropot_url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for ROPOTs.")
        
        soup = BeautifulSoup(resp.text, "lxml")
        ropots: list[dict[str, Any]] = []
        
        # Parse ROPOT list
        for row in soup.find_all("tr"):
            cells = row.find_all(["td", "th"])
            if len(cells) < 2:
                continue
            
            name_link = row.find("a", href=re.compile(r"ropot|test|start", re.I))
            if not name_link:
                name_link = row.find("a", href=True)
            
            if name_link:
                name_link_tag = cast(Tag, name_link)
                ropot_name = name_link_tag.get_text(strip=True)
                ropot_url_full = urljoin(str(resp.url), _get_attr_str(name_link_tag, "href"))
                
                description = ""
                deadline = ""
                attempts = ""
                
                for i, cell in enumerate(cells):
                    text = cell.get_text(" ", strip=True)
                    if i == 1 and not description:
                        description = text
                    elif i == 2 and not deadline:
                        deadline = text
                    elif i == 3 and not attempts:
                        attempts = text
                
                ropots.append({
                    "name": ropot_name,
                    "url": ropot_url_full,
                    "description": description,
                    "deadline": deadline,
                    "attempts": attempts,
                })
        
        return ropots
