"""
Study materials and homework functionality for IS MU client.
Handles listing/reading study materials, homework vaults, and submitting homework.
"""

from __future__ import annotations

import asyncio
import io
import logging
import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..config import BASE_URL
from ..exceptions import (
    ISMuniParseError,
    ISMuniPermissionError,
    ISMuniValidationError,
)

if TYPE_CHECKING:
    from ..client import ISMuniClient


logger = logging.getLogger("mcp_is_muni.modules.materials")


def _get_attr_str(tag: Tag, attr: str) -> str:
    """Safely get a string attribute from a BeautifulSoup Tag."""
    val = tag.get(attr, "")
    if isinstance(val, list):
        return val[0] if val else ""
    return str(val)


class MaterialsModule:
    """Module for study materials and homework operations."""

    def __init__(self, client: ISMuniClient):
        self.client = client

    async def list_study_materials(self, course_code: str, folder_path: str = "") -> dict[str, Any]:
        """
        List study materials and folders for a given course.
        """
        course_code = course_code.strip().upper()
        materials_url = f"/auth/dok/rfmgr.pl?furl=%2Fel%2Ffi%2Fcurrent%2F{course_code}%2Fum%2F&lang=en"

        try:
            courses = await self.client.courses.get_enrolled_courses()
            matched = next((c for c in courses if c["code"] == course_code), None)
            if matched and matched.get("materials_url"):
                materials_url = matched["materials_url"]
        except Exception:
            pass

        if folder_path:
            materials_url = urljoin(materials_url, folder_path)

        resp = await self.client._get(materials_url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required to access course study materials.")

        soup = BeautifulSoup(resp.text, "lxml")
        items: list[dict[str, Any]] = []

        for a in soup.find_all("a", href=True):
            a_tag = cast(Tag, a)
            href = _get_attr_str(a_tag, "href")
            text = a_tag.get_text(strip=True)

            if not text or href.startswith("javascript:") or href.startswith("#"):
                continue

            full_link = urljoin(str(resp.url), href)
            is_folder = "rfmgr.pl" in href or href.endswith("/")
            is_file = any(href.lower().split("?")[0].endswith(ext) for ext in
                          [".pdf", ".zip", ".ipynb", ".py", ".c", ".java", ".txt", ".docx", ".pptx", ".html"])

            if is_folder or is_file or "/el/" in href or "/dok/" in href:
                parent_row = a_tag.find_parent("tr")
                meta_info = parent_row.get_text(" | ", strip=True) if parent_row else text

                items.append({
                    "name": text,
                    "url": full_link,
                    "type": "folder" if is_folder else "file",
                    "details": meta_info,
                })

        return {
            "course_code": course_code,
            "base_url": str(resp.url),
            "items": items,
        }

    async def read_study_material(self, url: str, max_pages: int = 15, max_chars: int = 25000) -> dict[str, Any]:
        """
        Download and extract textual content from a study material (PDF, HTML, code, or TXT).
        """
        full_url = urljoin(BASE_URL, url)
        resp = await self.client._get(full_url)

        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required to read this material.")

        content_type = resp.headers.get("content-type", "").lower()

        if "application/pdf" in content_type or full_url.lower().split("?")[0].endswith(".pdf"):
            # Wrap blocking pypdf in thread
            def extract_pdf(content: bytes) -> dict[str, Any]:
                import pypdf
                reader = pypdf.PdfReader(io.BytesIO(content))
                total_pages = len(reader.pages)
                pages_to_read = min(total_pages, max_pages)

                extracted_text = []
                char_count = 0
                for i in range(pages_to_read):
                    p_text = reader.pages[i].extract_text() or ""
                    extracted_text.append(f"--- Page {i + 1} / {total_pages} ---\n{p_text}")
                    char_count += len(p_text)
                    if char_count >= max_chars:
                        extracted_text.append(f"\n[Truncated after page {i + 1} due to character limit]")
                        break

                return {
                    "total_pages": total_pages,
                    "pages_read": pages_to_read,
                    "text": "\n\n".join(extracted_text)[:max_chars],
                }

            pdf_data = await asyncio.to_thread(extract_pdf, resp.content)
            return {
                "url": full_url,
                "type": "pdf",
                **pdf_data,
            }

        elif any(t in content_type for t in ["text/html", "application/xhtml+xml"]):
            soup = BeautifulSoup(resp.text, "lxml")
            for tag in soup(["script", "style", "nav", "footer", "header"]):
                tag.decompose()
            clean_text = soup.get_text("\n", strip=True)
            return {
                "url": full_url,
                "type": "html",
                "text": clean_text[:max_chars],
                "truncated": len(clean_text) > max_chars,
            }

        else:
            text = resp.text
            return {
                "url": full_url,
                "type": "text",
                "text": text[:max_chars],
                "truncated": len(text) > max_chars,
            }

    async def get_homework_vaults(self, course_code: str, semester: str = "podzim2026", faculty: str = "fi") -> list[dict[str, Any]]:
        """
        Retrieve homework vaults (odevzdávárny) and assignment folders for a course.
        """
        code = course_code.strip().upper()
        urls_to_try = [
            f"/auth/el/{faculty}/{semester}/{code}/ode/?lang=en",
            f"/auth/el/1433/{semester}/{code}/ode/?lang=en",
            f"/auth/el/fi/current/{code}/ode/?lang=en",
        ]

        resp = None
        for u in urls_to_try:
            r = await self.client._get(u)
            if r.status_code == 200 and "login" not in str(r.url) and "muni.islogin.cz" not in str(r.url):
                resp = r
                break

        if not resp:
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        vaults: list[dict[str, Any]] = []
        content = soup.find(id="app_content") or soup

        for a in content.find_all("a", href=lambda h: h and "/ode/" in h and h != "./"):
            a_tag = cast(Tag, a)
            href = _get_attr_str(a_tag, "href")
            title = a_tag.get_text(strip=True)
            if not title or title.startswith("http") or title in ["to study materials", "go to course", "to Study Materials"]:
                continue
            full_url = urljoin(str(resp.url), href)
            parent = a_tag.find_parent("div") or a_tag.find_parent("tr") or a_tag.find_parent("li")
            desc = parent.get_text(" | ", strip=True) if parent else ""

            if not any(v["url"] == full_url for v in vaults):
                vaults.append({
                    "name": title,
                    "url": full_url,
                    "details": desc,
                })

        return vaults

    async def submit_homework_file(
        self,
        vault_url_or_path: str,
        file_path: str,
        display_name: str = "",
        description: str = "",
        overwrite: bool = True,
    ) -> dict[str, Any]:
        """
        Upload and submit a file into a homework vault (odevzdávárna) or IS file manager folder.
        """
        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise ISMuniValidationError(f"Local file does not exist: {file_path}")

        filename = path.name
        title = display_name.strip() or filename
        mime_type, _ = mimetypes.guess_type(str(path))
        if not mime_type:
            mime_type = "application/octet-stream"

        # Read file in thread to avoid blocking
        file_bytes = await asyncio.to_thread(path.read_bytes)

        parsed = urlparse(vault_url_or_path)
        target_path = parsed.path
        if not target_path.endswith("/"):
            target_path += "/"

        furl = target_path
        if furl.startswith("/auth"):
            furl = furl[len("/auth"):]

        post_url = target_path
        if not post_url.startswith("/auth"):
            post_url = "/auth" + post_url

        data = {
            "op": "vlso",
            "furl": furl,
            "kolize": "pr" if overwrite else "er",
            "info": "1",
            "lang": "en",
            "jmeno_souboru_0": filename,
            "nazev_0": title,
            "popis_0": description.strip(),
        }

        files = {
            "FILE_0": (filename, file_bytes, mime_type),
        }

        resp = await self.client._post(post_url, data=data, files=files)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for homework submission.")

        try:
            res_json = resp.json()
            if res_json.get("chyba"):
                raise ISMuniParseError(f"IS MU upload rejected: {res_json['chyba']}")
            return {
                "success": True,
                "vault_url": vault_url_or_path,
                "furl": furl,
                "filename": filename,
                "file_size_bytes": len(file_bytes),
                "display_name": title,
                "server_response": res_json,
                "message": f"Successfully submitted '{filename}' to '{furl}'.",
            }
        except Exception:
            if "chyba" in resp.text.lower() or resp.status_code >= 400:
                raise ISMuniParseError(f"IS MU upload error (HTTP {resp.status_code}): {resp.text[:300]}") from None
            return {
                "success": True,
                "vault_url": vault_url_or_path,
                "furl": furl,
                "filename": filename,
                "file_size_bytes": len(file_bytes),
                "display_name": title,
                "message": f"Submitted '{filename}' to '{furl}' (HTTP {resp.status_code}).",
            }
