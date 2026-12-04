"""Conversion helpers for the Notes tools."""

from typing import TypedDict

from pyicloud.services.notes.models.dto import Attachment, Note, NoteSummary


class NoteSummaryDict(TypedDict):
    """A note's metadata, as returned by ``get_notes``."""

    id: str
    title: str | None
    snippet: str | None
    modified: str | None
    folder_id: str | None
    folder_name: str | None
    is_deleted: bool
    is_locked: bool


class AttachmentDict(TypedDict):
    """One attachment's metadata, inside ``NoteDict.attachments``."""

    id: str
    filename: str | None
    uti: str | None
    size: int | None


class NoteDict(NoteSummaryDict):
    """A full note, as returned by ``read_note``, ``add_note``, ``edit_note``."""

    text: str | None
    has_attachments: bool | None
    attachments: list[AttachmentDict] | None


def _iso(dt) -> str | None:
    return dt.isoformat() if dt is not None else None


def summary_to_dict(note: NoteSummary) -> NoteSummaryDict:
    """Convert a pyicloud ``NoteSummary`` into a tool-friendly dict."""
    return {
        "id": note.id,
        "title": note.title,
        "snippet": note.snippet,
        "modified": _iso(note.modified_at),
        "folder_id": note.folder_id,
        "folder_name": note.folder_name,
        "is_deleted": note.is_deleted,
        "is_locked": note.is_locked,
    }


def attachment_to_dict(attachment: Attachment) -> AttachmentDict:
    """Convert a pyicloud ``Attachment`` into a tool-friendly dict."""
    return {
        "id": attachment.id,
        "filename": attachment.filename,
        "uti": attachment.uti,
        "size": attachment.size,
    }


def note_to_dict(note: Note) -> NoteDict:
    """Convert a pyicloud ``Note`` into a tool-friendly dict.

    ``attachments`` is ``None`` when the note was fetched without attachment
    metadata, an empty list when it has none.
    """
    return {
        **summary_to_dict(note),
        "text": note.text,
        "has_attachments": note.has_attachments,
        "attachments": (
            None
            if note.attachments is None
            else [attachment_to_dict(att) for att in note.attachments]
        ),
    }
