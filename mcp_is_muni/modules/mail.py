"""
Email functionality for IS MU client.
Handles listing emails, reading emails, and sending emails.
"""

from __future__ import annotations

import asyncio
import html
import logging
import mimetypes
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..exceptions import (
    ISMuniNotFoundError,
    ISMuniParseError,
    ISMuniPermissionError,
    ISMuniValidationError,
)

if TYPE_CHECKING:
    from ..client import ISMuniClient


logger = logging.getLogger("mcp_is_muni.modules.mail")


def _get_attr_str(tag: Tag, attr: str) -> str:
    """Safely get a string attribute from a BeautifulSoup Tag."""
    val = tag.get(attr, "")
    if isinstance(val, list):
        return val[0] if val else ""
    return str(val)


class MailModule:
    """Module for email operations."""

    def __init__(self, client: ISMuniClient):
        self.client = client

    async def get_student_emails(self, folder: str = "inbox", limit: int = 25) -> dict[str, Any]:
        """
        Retrieve list of student emails from university webmail (/auth/mail/).
        """
        folder_map = {
            "inbox": "1560343",
            "sent": "1564947",
            "odeslana": "1564947",
            "spam": "1604035",
            "trash": "1606193",
            "kos": "1606193",
            "archive": "1560603",
            "archiv": "1560603",
        }
        fid = folder_map.get(folder.lower(), folder)
        url = f"/auth/mail/?lang=en;folder_id={fid};count={limit}"
        resp = await self.client._get(url)
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for university email.")

        soup = BeautifulSoup(resp.text, "lxml")
        messages: list[dict[str, Any]] = []
        for r in soup.find_all("tr", id=lambda x: x and x.startswith("mail_")):
            r_tag = cast(Tag, r)
            mail_id = _get_attr_str(r_tag, "id").replace("mail_", "")
            class_str = _get_attr_str(r_tag, "class")
            is_unread = "riadok_new" in class_str

            from_col = r_tag.find(id=f"from_id_{mail_id}")
            from_adr = _get_attr_str(cast(Tag, from_col), "data-from_adr") if from_col else ""

            sender_name = r_tag.find(id=f"span_from_adr_{mail_id}") or r_tag.find(id=f"span_from_uco_{mail_id}")
            sender = sender_name.get_text(strip=True) if sender_name else ""

            subj_link = r_tag.find(id=f"read_link_{mail_id}")
            subject = subj_link.get_text(strip=True) if subj_link else ""

            cols = r_tag.find_all("td")
            date = cols[5].get_text(strip=True) if len(cols) > 5 else ""
            size = cols[6].get_text(strip=True) if len(cols) > 6 else ""

            messages.append({
                "id": mail_id,
                "is_unread": is_unread,
                "sender": sender,
                "sender_address": from_adr,
                "subject": subject,
                "date": date,
                "size": size,
            })
            if len(messages) >= limit:
                break

        return {
            "folder": folder,
            "folder_id": fid,
            "count": len(messages),
            "messages": messages,
        }

    async def read_email_message(self, mail_id: str) -> dict[str, Any]:
        """
        Read full body, headers, and metadata of a specific university email message.
        """
        resp = await self.client._post(
            "/auth/mail/mail_ajax?lang=en",
            data={"akce": "read_mail", "mail_list": mail_id},
        )
        if "login" in str(resp.url) or "muni.islogin.cz" in str(resp.url):
            raise ISMuniPermissionError("Authentication required for university email.")

        soup_xml = BeautifulSoup(resp.text, "xml")
        html_node = soup_xml.find("html")
        if not html_node:
            raise ISMuniNotFoundError(f"Message {mail_id} could not be loaded or was deleted.")

        raw_html = html.unescape(html_node.text)
        soup = BeautifulSoup(raw_html, "lxml")

        header_div = soup.find("div", class_="mailHeaders")
        sender = ""
        recipients = ""
        date = ""
        subject = ""

        if header_div:
            for line in header_div.get_text("\n", strip=True).splitlines():
                line_str = line.strip()
                if line_str.startswith("From:"):
                    sender = line_str.replace("From:", "").replace("add to contacts", "").strip()
                elif line_str.startswith("To:"):
                    recipients = line_str.replace("To:", "").strip()
                elif line_str.startswith("Date:"):
                    date = line_str.replace("Date:", "").strip()
                elif line_str.startswith("Subject:"):
                    subject = line_str.replace("Subject:", "").strip()

        body_div = soup.find("div", class_="mB_zprava")
        body_text = body_div.get_text("\n", strip=True) if body_div else ""

        dl_link = soup.find("a", id=lambda x: x and x.startswith("download_"))
        download_url = _get_attr_str(cast(Tag, dl_link), "href") if dl_link else ""

        return {
            "mail_id": mail_id,
            "sender": sender,
            "recipients": recipients,
            "date": date,
            "subject": subject,
            "body": body_text,
            "download_url": download_url,
        }

    async def download_attachment(self, mail_id: str, output_path: str = "") -> dict[str, Any]:
        """
        Download attachment from a university email message.
        Saves to specified output path (or safe default in current directory).
        """
        msg = await self.read_email_message(mail_id=mail_id)
        
        download_url = msg.get("download_url", "")
        if not download_url:
            raise ISMuniNotFoundError("No attachment download link found for this message.")
        
        # Make absolute URL if relative
        if download_url.startswith("/"):
            download_url = f"https://is.muni.cz{download_url}"
        
        resp = await self.client._get(download_url)
        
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
        if output_path and (output_path.endswith("/") or output_path.endswith("\\")):
            out_path = out_path / filename
        
        out_path.parent.mkdir(parents=True, exist_ok=True)
        
        # Write file in thread pool to avoid blocking
        await asyncio.to_thread(out_path.write_bytes, resp.content)
        
        return {
            "success": True,
            "saved_to": str(out_path),
            "size_bytes": len(resp.content),
            "filename": filename,
        }

    async def send_student_email(
        self,
        to: str,
        subject: str,
        body: str,
        cc: str = "",
        bcc: str = "",
        attachment_path: str = "",
    ) -> dict[str, Any]:
        """
        Send an email from the student's university account (/auth/mail/) with optional attachments.
        """
        if not to.strip():
            raise ISMuniValidationError("Recipient 'to' cannot be empty.")
        if not subject.strip():
            raise ISMuniValidationError("Email 'subject' cannot be empty.")

        get_resp = await self.client._get("/auth/mail/?lang=en;new_mail=1")
        if "login" in str(get_resp.url) or "muni.islogin.cz" in str(get_resp.url):
            raise ISMuniPermissionError("Authentication required to send university email.")

        soup = BeautifulSoup(get_resp.text, "lxml")
        form = soup.find("form", id="send_form")
        if not form:
            raise ISMuniParseError("Could not find email composition form on /auth/mail/.")

        form_tag = cast(Tag, form)

        af_inp = form_tag.find("input", attrs={"name": "attach_folder"})
        attach_folder = _get_attr_str(cast(Tag, af_inp), "value") if af_inp else ""

        af_sc_inp = form_tag.find("input", attrs={"name": "attach_folder_sc"})
        attach_folder_sc = _get_attr_str(cast(Tag, af_sc_inp), "value") if af_sc_inp else ""

        fid_inp = form_tag.find("input", attrs={"name": "folder_id"})
        folder_id = _get_attr_str(cast(Tag, fid_inp), "value") if fid_inp else ""

        sf_inp = form_tag.find("input", attrs={"name": "sent_folder"})
        sent_folder = _get_attr_str(cast(Tag, sf_inp), "value") if sf_inp else ""

        data = {
            "to": to.strip(),
            "cc": cc.strip(),
            "bcc": bcc.strip(),
            "reply-to": "",
            "subject": subject.strip(),
            "body": body,
            "send": "Send",
            "sent_folder": sent_folder,
            "attach_folder": attach_folder,
            "attach_folder_sc": attach_folder_sc,
            "message": "1",
            "folder_id": folder_id,
            "new_mail": "1",
            "get-old-attach": "1",
            "lang": "en",
            "dummy": "1",
        }

        files = None
        attachment_name = None
        if attachment_path:
            att_p = Path(attachment_path).expanduser().resolve()
            if not att_p.is_file():
                raise ISMuniValidationError(f"Attachment file not found: {attachment_path}")
            attachment_name = att_p.name
            m_type, _ = mimetypes.guess_type(str(att_p))
            file_bytes = await asyncio.to_thread(att_p.read_bytes)
            files = {
                "attach": (attachment_name, file_bytes, m_type or "application/octet-stream")
            }

        post_resp = await self.client._post("/auth/mail/?lang=en;new_mail=1", data=data, files=files)
        if "login" in str(post_resp.url) or "muni.islogin.cz" in str(post_resp.url):
            raise ISMuniPermissionError("Session expired during email dispatch.")

        resp_soup = BeautifulSoup(post_resp.text, "lxml")
        error_div = resp_soup.find("div", class_=re.compile(r"chyba|alert|error", re.I))
        error_class = _get_attr_str(cast(Tag, error_div), "class") if error_div else ""
        if error_div and "chyba" in error_class:
            err_text = error_div.get_text(" ", strip=True)
            raise ISMuniParseError(f"IS MU rejected email dispatch: {err_text}")

        return {
            "success": True,
            "to": to.strip(),
            "cc": cc.strip() if cc else None,
            "bcc": bcc.strip() if bcc else None,
            "subject": subject.strip(),
            "attachment": attachment_name,
            "message": "Email successfully dispatched through IS MU mailer.",
        }
