"""Apple Notes tools: the user's iCloud note folders and notes, through pyicloud."""
from typing import Annotated

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pyicloud.services.notes.exceptions import (
    NoteLockedError,
    NoteNotFound,
    NoteRevisionConflict,
    NotesError,
)

from icloud_assistant.app import mcp
from icloud_assistant.icloud import login
from icloud_assistant.notes.folders import (
    TRASH_FOLDER_ID,
    FolderDict,
    find_folder_by_id,
    folder_to_dict,
)
from icloud_assistant.notes.notes import NoteDict, NoteSummaryDict, note_to_dict, summary_to_dict

FolderId = Annotated[str, Field(
    description=(
        "ID of one of the user's note folders, exactly as it appears in the 'id' field "
        "of get_note_folders. This is not the folder's display name."
    ),
)]
NoteId = Annotated[str, Field(
    description="ID of the note, as returned in the 'id' field by get_notes, read_note, or add_note.",
)]
Title = Annotated[str, Field(
    description="The note's title.",
)]
Text = Annotated[str, Field(
    description=(
        "The note's body text. Notes are stored as plain text: line breaks are kept, "
        "but there is no markdown or rich-text formatting."
    ),
)]
Limit = Annotated[int, Field(
    ge=1,
    le=500,
    description="Maximum number of notes to return, newest first.",
)]


@mcp.tool()
def get_note_folders() -> list[FolderDict]:
    """List the user's iCloud Notes folders, including subfolders.

    Use the returned 'id' values for add_note's folder_id and get_notes' folder_id.
    A folder with is_trash set is the 'Recently Deleted' folder: notes there still
    read, but cannot be edited, and no notes can be added to it.
    """
    return [folder_to_dict(folder) for folder in login().notes.folders()]


@mcp.tool()
def get_notes(folder_id: Annotated[str | None, Field(
    description=(
        "ID of a folder from get_note_folders to list only that folder's notes. "
        "Pass null to list the most recently modified notes across all folders."
    ),
)] = None, limit: Limit = 50) -> list[NoteSummaryDict]:
    """List note titles and snippets, newest first.

    Deleted notes are not listed. A locked note shows up with is_locked and a title
    but no content: read_note cannot open it until the user unlocks it in the Notes
    app.
    """
    notes = login().notes
    if folder_id is None:
        found = [summary_to_dict(note) for note in notes.recents(limit=limit)]
    else:
        find_folder_by_id(notes, folder_id)
        found = [summary_to_dict(note) for note in notes.in_folder(folder_id, limit=limit)]
    return [note for note in found if not note["is_deleted"]]


@mcp.tool()
def read_note(note_id: NoteId) -> NoteDict:
    """Read a note's full plain-text content, title, and folder.

    Password-locked notes cannot be read: ask the user to unlock the note in the
    Notes app first. Attachments (images, tables, scans) are not included in 'text'.
    """
    note = _get_note(note_id)
    return note_to_dict(note)


@mcp.tool()
def add_note(folder_id: FolderId, title: Title, text: Text = "") -> NoteDict:
    """Create a note in one of the user's folders and return the created note.

    'title' becomes the first line of the note, which Apple Notes styles as its
    heading. 'text' is the rest of the note; keep it under roughly 100,000 words.
    The folder must be one of the user's own folders, not Recently Deleted.
    """
    notes = login().notes
    folder = find_folder_by_id(notes, folder_id)
    try:
        result = notes.create_note(title=title, text=text, folder_id=folder.id)
    except (NotesError, ValueError) as error:
        raise ToolError(f"Could not create the note: {error}")
    return note_to_dict(_get_note(result.id))


@mcp.tool()
def edit_note(
    note_id: NoteId,
    title: Annotated[str | None, Field(
        description="New title for the note, or null to keep the current one.",
    )] = None,
    text: Annotated[str | None, Field(
        description=(
            "New full body text replacing the note's entire visible content, or null "
            "to keep the current text. This cannot append to a note: pass the whole "
            "new content. Any formatting in the note is flattened to plain text."
        ),
    )] = None,
) -> NoteDict:
    """Replace a note's title and/or body text and return the updated note.

    The whole note body is replaced, so read_note the note first and give the full
    new text. Notes with attachments, checklists, tables, or scans, locked notes,
    and notes in Recently Deleted cannot be edited.
    """
    if title is None and text is None:
        raise ToolError("Pass a new title, new text, or both.")
    notes = login().notes
    note = _get_note(note_id)
    if note.record_change_tag is None:
        raise ToolError("This note cannot be edited (no revision found).")
    if text is None:
        if note.text is None:
            raise ToolError(
                "Could not read this note's current text, so it cannot be edited in "
                "place. Pass the full new text instead."
            )
        text = note.text
    if title is None:
        title = note.title or ""
    try:
        notes.update_note(
            note_id,
            title=title,
            text=text,
            expected_change_tag=note.record_change_tag,
        )
    except NoteRevisionConflict:
        raise ToolError(
            "The note changed since it was read. Call read_note again and retry the edit."
        )
    except NotesError as error:
        raise ToolError(f"This note cannot be edited: {error}")
    except ValueError as error:
        raise ToolError(f"Could not edit the note: {error}")
    return note_to_dict(_get_note(note_id))


@mcp.tool()
def move_note(note_id: NoteId, folder_id: FolderId) -> NoteDict:
    """Move a note to another of the user's iCloud Notes folders.

    Get folder_id from get_note_folders — not Recently Deleted (use delete_note
    for that). A note in Recently Deleted is restored into the given folder.
    Shared, locked or attachment-bearing notes may not be movable. Returns the
    moved note's details. Fails if the note or folder id doesn't exist.
    """
    notes = login().notes
    folder = find_folder_by_id(notes, folder_id)
    if folder.id == TRASH_FOLDER_ID:
        raise ToolError("To delete a note, use delete_note instead.")
    note = _get_note(note_id)
    if note.record_change_tag is None:
        raise ToolError("This note cannot be moved (no revision found).")
    try:
        if note.folder_id == TRASH_FOLDER_ID:
            notes.restore_note(
                note_id, folder_id=folder.id,
                expected_change_tag=note.record_change_tag,
            )
        else:
            notes.move_note(
                note_id, folder_id=folder.id,
                expected_change_tag=note.record_change_tag,
            )
    except NoteRevisionConflict:
        raise ToolError(
            "The note changed since it was read. Call read_note again and retry the move."
        )
    except NotesError as error:
        raise ToolError(f"This note cannot be moved: {error}")
    return note_to_dict(_get_note(note_id))


@mcp.tool()
def delete_note(note_id: NoteId) -> NoteDict:
    """Move a note to Recently Deleted, like swiping delete in the Notes app.

    This is a soft delete: the note stays in Recently Deleted, where the user
    can restore it for a limited time (about 30 days). It cannot permanently
    delete. Always confirm with the user which note to delete before calling
    this. Shared, locked or attachment-bearing notes may not be deletable.
    Returns the deleted note's details. Fails if no note has that id.
    """
    notes = login().notes
    note = _get_note(note_id)
    if note.folder_id == TRASH_FOLDER_ID:
        raise ToolError("The note is already in Recently Deleted.")
    if note.record_change_tag is None:
        raise ToolError("This note cannot be deleted (no revision found).")
    deleted = note_to_dict(note)
    try:
        notes.trash_note(note_id, expected_change_tag=note.record_change_tag)
    except NoteRevisionConflict:
        raise ToolError(
            "The note changed since it was read. Call read_note again and retry the delete."
        )
    except NotesError as error:
        raise ToolError(f"This note cannot be deleted: {error}")
    try:
        return note_to_dict(_get_note(note_id))
    except ToolError:
        return deleted


def _get_note(note_id: str):
    """Fetch a note by ID, mapping pyicloud errors to tool errors."""
    try:
        return login().notes.get(note_id)
    except NoteNotFound:
        raise ToolError(
            f"Note '{note_id}' not found. "
            "Call get_notes for the available note IDs."
        )
    except NoteLockedError:
        raise ToolError(
            "This note is locked with a password. Ask the user to unlock it in the "
            "Notes app, then try again."
        )
    except NotesError as error:
        raise ToolError(f"Could not read the note: {error}")
