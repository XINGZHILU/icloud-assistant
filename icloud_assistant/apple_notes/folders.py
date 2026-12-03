"""Folder resolution helpers for the Notes tools.

CloudKit only exposes folder record names (IDs). The Notes service resolves
each folder's display name, and folder IDs are what create/move/write calls
take, so the tools identify folders by `id` rather than by name.
"""

from typing import TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from pyicloud.services.notes.models.dto import NoteFolder

# The record name CloudKit uses for the "Recently Deleted" system folder.
TRASH_FOLDER_ID = "TrashFolder-CloudKit"


class FolderDict(TypedDict):
    """A Notes folder, as returned by ``get_note_folders``."""

    id: str
    name: str
    parent_id: str | None
    has_subfolders: bool | None
    is_trash: bool


def folder_to_dict(folder: NoteFolder) -> FolderDict:
    """Convert a pyicloud ``NoteFolder`` into a tool-friendly dict."""
    return {
        "id": folder.id,
        "name": folder.name or folder.id,
        "parent_id": folder.parent_id,
        "has_subfolders": folder.has_subfolders,
        "is_trash": folder.id == TRASH_FOLDER_ID,
    }


def find_folder_by_id(notes, folder_id: str) -> NoteFolder:
    """Resolve a folder ID to a ``NoteFolder``, or raise ``ToolError``.

    ``notes`` is a pyicloud ``NotesService``.
    """
    for folder in notes.folders():
        if folder.id == folder_id:
            return folder
    raise ToolError(
        f"Folder '{folder_id}' not found. "
        "Call get_note_folders for the available folder IDs."
    )
