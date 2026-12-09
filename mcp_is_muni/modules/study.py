"""
Study-related functionality for IS MU client.
Handles timetable, grades/notebooks, notices, search, study progress, credit summary, exam dates.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..config import BASE_URL
from ..exceptions import (
    ISMuniNotFoundError,
    ISMuniParseError,
    ISMuniPermissionError,
)

if TYPE_CHECKING:
    from ..client import ISMuniClient


logger = logging.getLogger("mcp_is_muni.modules.study")


def _get_attr_str(tag: Tag, attr: str) -> str:
    """Safely get a string attribute from a BeautifulSoup Tag."""
    val = tag.get(attr, "")
    if isinstance(val, list):
        return val[0] if val else ""
    return str(val)


class StudyModule:
    """Module for study-related operations."""

    def __init__(self, client: ISMuniClient):
        self.client = client

    async def get_timetable(self) -> list[dict[str, Any]]:
        """
        Fetch student schedule / timetable from /auth/student/rozvrh?lang=en.
        """
        resp = await self.client._get("/auth/student/rozvrh?lang=en")
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for timetable.")

        soup = BeautifulSoup(resp.text, "lxml")
        schedule: list[dict[str, Any]] = []

        events = soup.find_all(class_=re.compile(r"blok|udalost|rozvrh-bunka|item", re.IGNORECASE))
        for ev in events:
            txt = ev.get_text(" ", strip=True)
            if txt:
                schedule.append({"details": txt})

        for tr in soup.find_all("tr"):
            day_th = tr.find(["th", "td"], class_=re.compile(r"den|day", re.IGNORECASE))
            if day_th:
                day_name = day_th.get_text(strip=True)
                items = [td.get_text(" ", strip=True) for td in tr.find_all("td") if td.get_text(strip=True)]
                if items:
                    schedule.append({"day": day_name, "items": items})

        return schedule

    async def export_timetable_ics(self, output_path: str = "") -> str:
        """
        Export student timetable as RFC 5545 iCalendar (.ics) string.
        Converts get_timetable data into valid .ics format.
        Optionally writes to a file if output_path is provided.
        """
        await self.get_timetable()  # Verify access
        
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
        
        # Parse timetable entries - the structure from get_timetable is basic
        # We need to parse the raw HTML more carefully for proper ICS export
        # For now, fetch the raw timetable page and parse it properly
        resp = await self.client._get("/auth/student/rozvrh?lang=en")
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for timetable.")
        
        soup = BeautifulSoup(resp.text, "lxml")
        
        # Find the main timetable table
        # IS MU timetable uses tables with specific structure
        current_semester_start = None
        
        # Try to find semester date range
        for text in soup.stripped_strings:
            if "semester" in text.lower() or "období" in text.lower():
                # Try to extract dates
                import re as re_module
                date_matches = re_module.findall(r"(\d{1,2}\.\d{1,2}\.\d{4})", text)
                if len(date_matches) >= 1:
                    try:
                        current_semester_start = datetime.strptime(date_matches[0], "%d.%m.%Y")
                        break
                    except ValueError:
                        pass
        
        # If no semester start found, use current week's Monday
        if not current_semester_start:
            today = datetime.now()
            current_semester_start = today - timedelta(days=today.weekday())
        
        # Czech day names to weekday numbers (0=Monday)
        day_map = {
            "pondělí": 0, "pondeli": 0, "mon": 0,
            "úterý": 1, "utery": 1, "tue": 1,
            "středa": 2, "streda": 2, "wed": 2,
            "čtvrtek": 3, "ctvrtek": 3, "thu": 3,
            "pátek": 4, "patek": 4, "fri": 4,
            "sobota": 5, "sat": 5,
            "neděle": 6, "nedele": 6, "sun": 6,
        }
        
        # Parse the timetable grid
        for table in soup.find_all("table"):
            # Look for timetable grid tables
            rows = table.find_all("tr")
            for row in rows:
                cells = row.find_all(["td", "th"])
                if not cells:
                    continue
                
                # First cell might be time or day
                first_cell = cells[0].get_text(" ", strip=True).lower()
                
                # Check if this row represents a day
                day_idx = None
                for day_name, idx in day_map.items():
                    if day_name in first_cell:
                        day_idx = idx
                        break
                
                if day_idx is not None:
                    # This row has events for a specific day
                    for cell in cells[1:]:
                        cell_text = cell.get_text(" ", strip=True)
                        if not cell_text or cell_text == "&nbsp;":
                            continue
                        
                        # Parse event from cell
                        # Format typically: Course Name\nRoom\nTeacher\nTime
                        event_lines = [line.strip() for line in cell_text.split("\n") if line.strip()]
                        if not event_lines:
                            continue
                        
                        summary = event_lines[0]
                        location = ""
                        description = ""
                        
                        for line in event_lines[1:]:
                            if any(kw in line.lower() for kw in ["učebna", "ucebna", "room", "místnost", "mistnost"]):
                                location = line
                            elif any(kw in line.lower() for kw in ["učitel", "ucitel", "teacher", "vyučující", "vyucujici"]):
                                description = line
                        
                        # Try to find time from cell attributes or nearby th
                        time_start: str = "08:00:00"
                        time_end: str = "09:30:00"
                        
                        # Look for time in the cell or row headers
                        time_cell = row.find_previous_sibling("tr")
                        if time_cell:
                            time_text = time_cell.get_text(" ", strip=True)
                            time_match = re.search(r"(\d{1,2}):(\d{2})\s*[-–]\s*(\d{1,2}):(\d{2})", time_text)
                            if time_match:
                                time_start = f"{int(time_match.group(1)):02d}:{time_match.group(2)}:00"
                                time_end = f"{int(time_match.group(3)):02d}:{time_match.group(4)}:00"
                        
                        # Calculate event date
                        event_date = current_semester_start + timedelta(days=day_idx)
                        dtstart = event_date.strftime(f"%Y%m%dT{time_start.replace(':', '')}")
                        dtend = event_date.strftime(f"%Y%m%dT{time_end.replace(':', '')}")
                        
                        # Generate UID
                        uid_base = f"{summary}-{dtstart}-{location}"
                        import hashlib
                        uid = hashlib.md5(uid_base.encode()).hexdigest()[:16] + "@is.muni.cz"
                        
                        lines.extend([
                            "BEGIN:VEVENT",
                            f"UID:{uid}",
                            f"DTSTAMP:{datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')}",
                            f"DTSTART:{dtstart}",
                            f"DTEND:{dtend}",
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
            import asyncio
            from pathlib import Path
            out_path = Path(output_path).expanduser()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(out_path.write_text, ics_content, encoding="utf-8")
        
        return ics_content

    async def get_grades_and_notebooks(self, course_code: str = "") -> list[dict[str, Any]]:
        """
        Fetch evaluation notebooks (poznámkové bloky) and points.
        """
        resp = await self.client._get("/auth/student/poznamkove_bloky?lang=en")
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for notebooks.")

        soup = BeautifulSoup(resp.text, "lxml")
        results: list[dict[str, Any]] = []

        tables = soup.find_all("table")
        for tbl in tables:
            rows = tbl.find_all("tr")
            for r in rows:
                text = r.get_text(" | ", strip=True)
                if not text:
                    continue
                if not course_code or course_code.upper() in text.upper():
                    results.append({"evaluation": text})

        return results

    async def get_student_notices(self, limit: int = 10) -> list[dict[str, Any]]:
        """
        Fetch notices and announcements from student noticeboard.
        """
        resp = await self.client._get("/auth/student/nastenka?lang=en")
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for noticeboard.")

        soup = BeautifulSoup(resp.text, "lxml")
        notices: list[dict[str, Any]] = []

        items = soup.find_all(class_=re.compile(r"zprava|prispevek|notice|post", re.IGNORECASE))
        if not items:
            items = soup.find_all(["article", "li"])

        for it in items[:limit]:
            title_elem = it.find(["h2", "h3", "h4", "strong", "a"])
            title = title_elem.get_text(strip=True) if title_elem else "Notice"
            body = it.get_text(" ", strip=True)
            if len(body) > 10:
                notices.append({"title": title, "content": body[:1000]})

        return notices

    async def search_is(self, query: str) -> list[dict[str, Any]]:
        """
        Execute search in IS MU across people, courses, and documents.
        """
        endpoint = "/auth/vyhledavani/" if self.client._cookies_loaded else "/vyhledavani/"
        url = f"{endpoint}?search={quote(query)}&lang=en"

        resp = await self.client._get(url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            resp = await self.client._get(f"/vyhledavani/?search={quote(query)}&lang=en")

        soup = BeautifulSoup(resp.text, "lxml")
        results: list[dict[str, Any]] = []
        seen_urls = set()

        for li in soup.find_all(["li", "div"], class_=re.compile(r"vysledek|result|polozka", re.IGNORECASE)):
            a = li.find("a", href=True)
            if not a:
                continue
            href = _get_attr_str(cast(Tag, a), "href")
            link = urljoin(BASE_URL, href)
            if link in seen_urls:
                continue
            seen_urls.add(link)
            results.append({
                "title": a.get_text(strip=True),
                "url": link,
                "snippet": li.get_text(" ", strip=True)[:400],
            })

        if not results:
            for a in soup.find_all("a", href=True):
                href = _get_attr_str(cast(Tag, a), "href")
                if any(x in href for x in ["/course/", "/predmet", "/dok/", "/lide/", "/auth/"]):
                    link = urljoin(BASE_URL, href)
                    if link in seen_urls:
                        continue
                    seen_urls.add(link)
                    parent = a.find_parent(["p", "div", "li", "td"])
                    snippet = parent.get_text(" ", strip=True) if parent else a.get_text(strip=True)
                    results.append({
                        "title": a.get_text(strip=True),
                        "url": link,
                        "snippet": snippet[:400],
                    })

        return results[:25]

    async def _discover_study_id(self) -> str:
        """Find active study ID from student portal."""
        r = await self.client._get("/auth/student/?lang=en")
        m = re.search(r"studium=(\d+)", r.text)
        return m.group(1) if m else ""

    async def get_study_progress_check(self, study_id: str = "") -> dict[str, Any]:
        """
        Perform official degree audit check (Kontrola průchodu studiem) using assigned monitoring templates.
        """
        if not study_id:
            study_id = await self._discover_study_id()
        if not study_id:
            raise ISMuniNotFoundError("Could not determine student study ID (studium).")

        form_url = f"/auth/student/moje_kontrola_studia?studium={study_id};lang=en"
        r_form = await self.client._get(form_url)
        if "login" in str(r_form.url) or "muni.islogin.cz" in str(r_form.url):
            raise ISMuniPermissionError("Authentication required for study progress check.")

        soup_form = BeautifulSoup(r_form.text, "lxml")
        form = soup_form.find("form", action=re.compile(r"moje_kontrola_studia"))

        post_data: dict[str, str] = {}
        if form:
            for inp in form.find_all("input"):
                n = inp.get("name")
                v = inp.get("value", "")
                if n:
                    n_str = str(n) if not isinstance(n, list) else (n[0] if n else "")
                    v_str = str(v) if not isinstance(v, list) else (v[0] if v else "")
                    if n_str:
                        post_data[n_str] = v_str
            post_data["sabprokon_tl"] = "Check my studies"
        else:
            post_data = {
                "studium": study_id,
                "lang": "en",
                "sabprokon_tl": "Check my studies",
            }

        r_post = await self.client._post(form_url, data=post_data)
        soup_res = BeautifulSoup(r_post.text, "lxml")

        # Find the monitoring template results block
        template_node = soup_res.find(string=re.compile(r"The courses completed are marked green", re.I))
        if not template_node:
            raise ISMuniParseError("Could not find degree audit results in response.")

        p_container: Tag | None = None
        p_str = soup_res.find(string=re.compile(r"Povinné předměty", re.I))
        if p_str:
            p_container = p_str.find_parent("p")
        if not p_container:
            p_container = template_node.find_parent("form") or soup_res.find("main")
        else:
            p_container = p_container.find_parent("p")

        if not p_container:
            p_container = soup_res.find("main")

        lines: list[list[Any]] = []
        curr: list[Any] = []
        if p_container:
            for child in p_container.children:
                if isinstance(child, Tag) and child.name == "br":
                    lines.append(curr)
                    curr = []
                else:
                    curr.append(child)
        if curr:
            lines.append(curr)

        groups: list[dict[str, Any]] = []
        current_group: dict[str, Any] | None = None

        for line in lines:
            line_soup = BeautifulSoup("".join(str(c) for c in line), "lxml")
            txt = line_soup.get_text(" ", strip=True)
            if not txt:
                continue

            status = "unknown"
            if line_soup.find("font", color="green") or txt.startswith("o "):
                status = "completed"
            elif line_soup.find("span", class_="maybe") or txt.startswith("? "):
                status = "enrolled"
            elif line_soup.find("font", color="red") or txt.startswith("x "):
                status = "missing"

            a = line_soup.find("a", href=re.compile(r"/course/|/predmet"))
            if a:
                a_tag = cast(Tag, a)
                course_code = a_tag.get_text(strip=True)
                desc = txt
                for prefix in ["o ", "x ", "? "]:
                    if desc.startswith(prefix):
                        desc = desc[len(prefix):]
                if desc.startswith(course_code):
                    desc = desc[len(course_code):].strip()

                href = _get_attr_str(a_tag, "href")
                course_item = {
                    "code": course_code,
                    "status": status,
                    "description": desc,
                    "url": urljoin(BASE_URL, href),
                }
                if current_group:
                    current_group["courses"].append(course_item)
            else:
                clean_title = re.sub(r"^[ox\?]\s*", "", txt)
                if any(x in clean_title.lower() for x in ["check your studies", "templates assigned", "select one or more"]):
                    continue
                current_group = {
                    "group_name": clean_title,
                    "status": status,
                    "courses": [],
                }
                groups.append(current_group)

        missing_count = sum(1 for g in groups if g["status"] == "missing")
        completed_count = sum(1 for g in groups if g["status"] == "completed")

        return {
            "study_id": study_id,
            "groups_total": len(groups),
            "groups_completed": completed_count,
            "groups_pending": missing_count,
            "groups": groups,
        }

    async def get_study_credit_summary(self, study_id: str = "") -> dict[str, Any]:
        """
        Retrieve earned credits, grade averages, and enrolled credits per semester.
        """
        if not study_id:
            study_id = await self._discover_study_id()
        if not study_id:
            raise ISMuniNotFoundError("Could not determine student study ID (studium).")

        url = f"/auth/student/moje_znamky?studium={study_id};vsob=1;lang=en"
        resp = await self.client._get(url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for grades and credit summary.")

        soup = BeautifulSoup(resp.text, "lxml")
        semesters: list[dict[str, Any]] = []
        current_sem: dict[str, Any] | None = None

        for tr in soup.find_all("tr"):
            span = tr.find("span", class_="table_obdobi_nadpis")
            if span:
                current_sem = {
                    "semester": span.get_text(strip=True),
                    "credits_earned": 0,
                    "credits_enrolled": 0,
                    "courses": [],
                }
                semesters.append(current_sem)
                continue

            if current_sem:
                tds = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
                if len(tds) >= 4 and not any(k in tds[0].lower() for k in ["course", "předmět", "grade average", "studijní průměr"]):
                    name_code = tds[0]
                    cr_str = tds[1]
                    eval_str = tds[3]
                    try:
                        cr = int(cr_str)
                    except ValueError:
                        cr = 0

                    is_completed = any(
                        eval_str.startswith(f"Evaluation: {g}") or eval_str.startswith(f"Evaluation:{g}")
                        for g in ["A", "B", "C", "D", "E", "Z", "P", "FC", "FE"]
                    )
                    if is_completed:
                        current_sem["credits_earned"] += cr
                    else:
                        current_sem["credits_enrolled"] += cr

                    current_sem["courses"].append({
                        "course": name_code,
                        "credits": cr,
                        "evaluation": eval_str,
                        "completed": is_completed,
                    })

        total_earned = sum(s["credits_earned"] for s in semesters)
        total_enrolled = sum(s["credits_enrolled"] for s in semesters)

        return {
            "study_id": study_id,
            "total_credits_earned": total_earned,
            "current_credits_enrolled": total_enrolled,
            "total_credits_expected_after_term": total_earned + total_enrolled,
            "degree_target_credits": 120,
            "credits_remaining_for_degree": max(0, 120 - (total_earned + total_enrolled)),
            "semesters": semesters,
        }

    async def get_exam_dates(self, term_id: str = "", study_id: str = "") -> dict[str, Any]:
        """
        Retrieve examination dates, midterm test slots, enrolled reservations, capacities, and deadlines.
        """
        url = "/auth/student/prihl_na_zkousky?lang=en"
        params = []
        if term_id:
            params.append(f"obdobi={term_id}")
        if study_id:
            params.append(f"studium={study_id}")
        if params:
            url += ";" + ";".join(params)

        resp = await self.client._get(url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for examination dates.")

        soup = BeautifulSoup(resp.text, "lxml")

        # 1. Reserved slots
        reserved_slots: list[dict[str, Any]] = []
        for table in soup.find_all("table", class_="data1"):
            rows = table.find_all("tr")
            for i in range(0, len(rows), 2):
                r_head = rows[i]
                course_series = r_head.get_text(strip=True)
                if i + 1 < len(rows):
                    r_detail = rows[i + 1]
                    detail_link = r_detail.find("a", href=lambda h: h and "zkt=" in h)
                    zkt_id = ""
                    if detail_link:
                        href = _get_attr_str(cast(Tag, detail_link), "href")
                        zkt_match = re.search(r"zkt=(\d+)", href)
                        zkt_id = zkt_match.group(1) if zkt_match else ""

                    tds = r_detail.find_all("td")
                    if len(tds) >= 2:
                        info_td = tds[1]
                        b_tag = info_td.find("b")
                        datetime_room = b_tag.get_text(strip=True) if b_tag else ""
                        full_text = info_td.get_text(" \n ", strip=True)

                        res_match = re.search(r"reservations:\s*(\d+),\s*max\.\s*(\d+)", full_text)
                        reservations = int(res_match.group(1)) if res_match else None
                        max_capacity = int(res_match.group(2)) if res_match else None

                        open_match = re.search(r"open for reservations from\s+([^\n]+)", full_text)
                        open_date = open_match.group(1).strip() if open_match else ""

                        note = ""
                        for f in info_td.find_all("font"):
                            f_txt = f.get_text(strip=True)
                            if (
                                not f_txt.startswith("open for")
                                and not f_txt.startswith("Posted:")
                                and "cancel" not in f_txt.lower()
                                and "swap" not in f_txt.lower()
                            ):
                                note = f_txt
                                break

                        course_code_match = re.match(r"([A-Z0-9]{4,8})\b", course_series)
                        course_code = course_code_match.group(1) if course_code_match else ""

                        reserved_slots.append({
                            "slot_id": zkt_id,
                            "course_code": course_code,
                            "course_series": course_series,
                            "datetime_room": datetime_room,
                            "reservations": reservations,
                            "max_capacity": max_capacity,
                            "open_for_reservations": open_date,
                            "note": note,
                            "can_cancel": bool(r_detail.find("a", class_="odhlaseni")),
                        })

        # 2. Upcoming series & dates
        series_list: list[dict[str, Any]] = []
        for a in soup.find_all("a", href=lambda h: h and "serie=" in h and "odhlasit" not in h):
            a_tag = cast(Tag, a)
            href = _get_attr_str(a_tag, "href")
            series_title = a_tag.get_text(strip=True)
            predmet_match = re.search(r"predmet=(\d+)", href)
            serie_match = re.search(r"serie=(\d+)", href)
            predmet_id = predmet_match.group(1) if predmet_match else ""
            serie_id = serie_match.group(1) if serie_match else ""

            series_url = href
            if series_url.startswith("."):
                series_url = "/auth/student" + series_url[1:]

            s_resp = await self.client._get(series_url)
            s_soup = BeautifulSoup(s_resp.text, "lxml")
            slots: list[dict[str, Any]] = []
            s_table = s_soup.find("table", class_="data1")
            if s_table:
                for s_tr in s_table.find_all("tr", valign="top"):
                    s_tds = s_tr.find_all("td")
                    if len(s_tds) >= 3:
                        st_enroll = s_tds[0].get_text(" ", strip=True)
                        s_detail_link = s_tds[1].find("a", href=lambda h: h and "zkt=" in h)
                        s_zkt_id = ""
                        if s_detail_link:
                            s_detail_href = _get_attr_str(cast(Tag, s_detail_link), "href")
                            s_zkt_match = re.search(r"zkt=(\d+)", s_detail_href)
                            s_zkt_id = s_zkt_match.group(1) if s_zkt_match else ""

                        s_info_td = s_tds[2]
                        s_b = s_info_td.find("b")
                        s_dt_room = s_b.get_text(strip=True) if s_b else ""
                        s_full_text = s_info_td.get_text(" \n ", strip=True)

                        s_res_match = re.search(r"reservations:\s*(\d+),\s*max\.\s*(\d+)", s_full_text)
                        s_res = int(s_res_match.group(1)) if s_res_match else None
                        s_max = int(s_res_match.group(2)) if s_res_match else None

                        s_open_match = re.search(r"open for reservations from\s+([^\n]+)", s_full_text)
                        s_open = s_open_match.group(1).strip() if s_open_match else ""

                        s_note = ""
                        for f in s_info_td.find_all("font"):
                            f_txt = f.get_text(strip=True)
                            if (
                                not f_txt.startswith("open for")
                                and not f_txt.startswith("Posted:")
                                and "attempt to" not in f_txt
                                and "swap at" not in f_txt
                            ):
                                s_note = f_txt
                                break

                        slots.append({
                            "slot_id": s_zkt_id,
                            "status": st_enroll,
                            "datetime_room": s_dt_room,
                            "reservations": s_res,
                            "max_capacity": s_max,
                            "open_for_reservations": s_open,
                            "note": s_note,
                        })

            course_code_match = re.match(r"([A-Z0-9]{4,8})\b", series_title)
            series_list.append({
                "course_code": course_code_match.group(1) if course_code_match else "",
                "series_title": series_title,
                "predmet_id": predmet_id,
                "serie_id": serie_id,
                "slots": slots,
            })

        # 3. Courses without dates
        no_exam_courses: list[str] = []
        for t in soup.find_all("table", class_="navodek"):
            if "no examination date has been posted" in t.get_text():
                ul = t.find_next_sibling("ul")
                if ul:
                    no_exam_courses = [item.strip() for item in re.findall(r"<li>\s*([^<\n]+)", str(ul)) if item.strip()]

        return {
            "reserved_slots": reserved_slots,
            "upcoming_series": series_list,
            "courses_without_exam_dates": no_exam_courses,
        }
