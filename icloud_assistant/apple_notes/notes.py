"""Conversion helpers for the Notes tools."""

from typing import TypedDict

from pyicloud.services.notes.models.dto import Note, NoteSummary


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


class NoteDict(NoteSummaryDict):
    """A full note, as returned by ``read_note``, ``add_note``, ``edit_note``."""

    text: str | None
    has_attachments: bool | None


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


def note_to_dict(note: Note) -> NoteDict:
    """Convert a pyicloud ``Note`` into a tool-friendly dict."""
    return {
        **summary_to_dict(note),
        "text": note.text,
        "has_attachments": note.has_attachments,
    }
