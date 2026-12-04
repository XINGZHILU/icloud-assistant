"""Convert pyicloud Mail objects into plain JSON dicts for the tools."""
import re
from datetime import datetime, timezone
from typing import TypedDict

from pyicloud.services.mail import (
    MailBody,
    MailDraft,
    MailFolder,
    MailMessage,
    MailPart,
    MailSender,
)

MIME_PART_PATTERN = r"^[0-9]+(?:\.[0-9]+)*$"

# The service returns Apple's server folder names, not localized UI labels;
# these exact names are the only role signal it exposes.
INBOX_FOLDER_NAME = "Inbox"
DRAFTS_FOLDER_NAME = "Drafts"
TRASH_FOLDER_NAME = "Deleted Messages"

FOLDER_ROLES = {
    INBOX_FOLDER_NAME: "inbox",
    TRASH_FOLDER_NAME: "trash",
    DRAFTS_FOLDER_NAME: "drafts",
    "Sent Messages": "sent",
    "Junk": "junk",
    "Archive": "archive",
}


class MailFolderDict(TypedDict):
    id: str
    name: str
    role: str | None
    message_count: int | None
    is_drafts: bool


class MailSenderDict(TypedDict):
    address: str
    display_name: str


class AttachmentDict(TypedDict):
    index: int
    part_id: str
    filename: str | None
    content_type: str
    size: int | None
    mail_drop: bool


class MailMessageDict(TypedDict):
    id: str
    uid: int
    folder_id: str
    folder: str
    thread_id: str | None
    subject: str | None
    sender: str | None
    to: str | None
    cc: str | None
    date: str | None
    size: int | None
    has_attachments: bool
    read: bool | None
    flagged: bool | None
    preview: str | None


class MailMessageDetailDict(MailMessageDict):
    headers: str | None
    text: str | None
    html: str | None
    attachments: list[AttachmentDict]
    thread: list[MailMessageDict]


class MailDraftDict(TypedDict):
    draft_id: str
    uid: int
    folder_id: str
    subject: str | None
    sender: str
    to: list[str]
    cc: list[str]
    bcc: list[str]
    attachments: list[str]
    retained_drafts: list[str]


def _iso(timestamp: float | None) -> str | None:
    """stateInternalDate/thread timestamps are epoch seconds or milliseconds."""
    if timestamp is None:
        return None
    if timestamp > 1e11:  # milliseconds past the epoch
        timestamp = timestamp / 1000
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def folder_to_dict(folder: MailFolder, drafts_folder_id: str | None = None) -> MailFolderDict:
    return {
        "id": folder.id,
        "name": folder.name,
        "role": FOLDER_ROLES.get(folder.name),
        "message_count": folder.message_count,
        "is_drafts": drafts_folder_id is not None and folder.id == drafts_folder_id,
    }


def sender_to_dict(sender: MailSender) -> MailSenderDict:
    return {"address": sender.address, "display_name": sender.display_name}


def safe_part_id(part: MailPart) -> str:
    """cloudpart IDs embed a signed Mail Drop URL; never expose it to agents."""
    if part.is_mail_drop or part.id.startswith("cloudpart:"):
        return "cloudpart:<redacted>"
    return part.id


def attachment_dicts(message: MailMessage) -> list[AttachmentDict]:
    """Attachments only, with the 1-based index the download tool takes."""
    return [
        {
            "index": index,
            "part_id": safe_part_id(part),
            "filename": part.filename,
            "content_type": part.content_type,
            "size": part.size,
            "mail_drop": part.is_mail_drop,
        }
        for index, part in enumerate(message.parts, start=1)
        if part.is_attachment
    ]


def message_to_dict(
        message: MailMessage,
        *,
        read: bool | None,
        flagged: bool | None,
        preview: str | None = None,
) -> MailMessageDict:
    return {
        "id": message.id,
        "uid": message.uid,
        "folder_id": message.folder.id,
        "folder": message.folder.name,
        "thread_id": message.thread_id,
        "subject": message.subject,
        "sender": message.sender,
        "to": message.to,
        "cc": message.cc,
        "date": _iso(message.internal_date),
        "size": message.size,
        "has_attachments": bool(message.has_attachment),
        "read": read,
        "flagged": flagged,
        "preview": preview,
    }


def _text_parts(message: MailMessage) -> list[MailPart]:
    """The MIME parts body() requests, matching the service's own selection."""
    return [
        part
        for part in message.parts
        if not part.is_attachment
        and re.fullmatch(MIME_PART_PATTERN, part.id)
        and part.content_type.split(";", 1)[0].strip().lower() in ("text/plain", "text/html")
    ]


def body_text_and_html(message: MailMessage, body: MailBody) -> tuple[str | None, str | None]:
    """Zip requested part metadata with returned parts, in request order."""
    metas = _text_parts(message)
    text = html = None
    for index, part in enumerate(body.parts):
        content_type = (
            metas[index].content_type.split(";", 1)[0].strip().lower()
            if index < len(metas)
            else None
        )
        if content_type == "text/html":
            html = part.content if html is None else html + part.content
        else:
            text = part.content if text is None else text + part.content
    return text, html


def detail_to_dict(
        message: MailMessage,
        *,
        read: bool | None,
        flagged: bool | None,
        preview: str | None = None,
        body: MailBody | None = None,
) -> MailMessageDetailDict:
    text = html = headers = None
    if body is not None:
        headers = body.headers or None
        text, html = body_text_and_html(message, body)
    detail: MailMessageDetailDict = {
        **message_to_dict(message, read=read, flagged=flagged, preview=preview),
        "headers": headers,
        "text": text,
        "html": html,
        "attachments": attachment_dicts(message),
        "thread": [],
    }
    return detail


def draft_to_dict(draft: MailDraft) -> MailDraftDict:
    return {
        "draft_id": draft.message.id,
        "uid": draft.message.uid,
        "folder_id": draft.message.folder.id,
        "subject": draft.message.subject,
        "sender": draft.sender.address,
        "to": list(draft.to),
        "cc": list(draft.cc),
        "bcc": list(draft.bcc),
        "attachments": [a.reference.name for a in draft.attachments],
        "retained_drafts": [m.id for m in draft.retained_drafts],
    }
