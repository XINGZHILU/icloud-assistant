"""Apple Notes tools: the user's iCloud note folders and notes, through pyicloud."""
from typing import Annotated, TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pyicloud.services.notes.exceptions import (
    NoteLockedError,
    NoteNotFound,
    NoteRevisionConflict,
    NotesError,
)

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
FolderName = Annotated[str, Field(
    description="The folder's display name: a single non-empty line of text.",
)]


class AttachmentDownloadDict(TypedDict):
    """Result of ``download_note_attachment``."""

    attachment_id: str
    filename: str | None
    path: str


def get_note_folders() -> list[FolderDict]:
    """List the user's iCloud Notes folders, including subfolders.

    Use the returned 'id' values for add_note's folder_id and get_notes' folder_id.
    A folder with is_trash set is the 'Recently Deleted' folder: notes there still
    read, but cannot be edited, and no notes can be added to it.
    """
    return [folder_to_dict(folder) for folder in login().notes.folders()]


def create_note_folder(
    name: FolderName,
    parent_folder_id: Annotated[str | None, Field(
        description=(
            "ID of an existing folder from get_note_folders to create the new "
            "folder inside it as a subfolder, or null to create a top-level folder."
        ),
    )] = None,
) -> FolderDict:
    """Create a folder in the user's iCloud Notes and return the new folder.

    Folders only organise notes: creating one never touches any note. Pass a
    parent_folder_id to nest it inside another of the user's folders — not
    inside Recently Deleted. Confirm with the user before creating folders
    they didn't ask for.
    """
    notes = login().notes
    if parent_folder_id is not None:
        parent = find_folder_by_id(notes, parent_folder_id)
        if parent.id == TRASH_FOLDER_ID:
            raise ToolError("Folders cannot be created inside Recently Deleted.")
    try:
        result = notes.create_folder(name, parent_id=parent_folder_id)
    except (NotesError, ValueError) as error:
        raise ToolError(f"Could not create the folder: {error}")
    try:
        return folder_to_dict(find_folder_by_id(notes, result.id))
    except ToolError:
        return {
            "id": result.id,
            "name": name,
            "parent_id": parent_folder_id,
            "has_subfolders": None,
            "is_trash": False,
        }


def update_note_folder(
    folder_id: FolderId,
    name: Annotated[str | None, Field(
        description="New display name for the folder, or null to keep it.",
    )] = None,
    parent_folder_id: Annotated[str | None, Field(
        description=(
            "ID of a folder from get_note_folders to move this folder into as a "
            "subfolder, or null to keep its current location. The folder cannot "
            "be moved into itself or one of its own subfolders."
        ),
    )] = None,
) -> FolderDict:
    """Rename and/or move one of the user's own Notes folders in a single call.

    Renaming or moving a folder never changes the notes inside it — they stay
    in the folder. Get folder_id and parent_folder_id from get_note_folders.
    The Recently Deleted folder cannot be renamed or moved, and a folder cannot
    be moved into Recently Deleted (folders there are not restorable).
    Confirm with the user before renaming or moving a folder.
    """
    if name is None and parent_folder_id is None:
        raise ToolError("Pass a new name, a new parent folder, or both.")
    notes = login().notes
    folder = find_folder_by_id(notes, folder_id)
    if folder.id == TRASH_FOLDER_ID:
        raise ToolError("The Recently Deleted folder cannot be renamed or moved.")
    if parent_folder_id is not None:
        parent = find_folder_by_id(notes, parent_folder_id)
        if parent.id == TRASH_FOLDER_ID:
            raise ToolError("A folder cannot be moved into Recently Deleted.")
        if parent.id == folder.id:
            raise ToolError("A folder cannot be moved into itself.")
    change_tag = folder.record_change_tag
    if change_tag is None:
        raise ToolError("This folder cannot be changed (no revision found).")
    try:
        if name is not None:
            result = notes.rename_folder(
                folder.id, name, expected_change_tag=change_tag
            )
            change_tag = result.record_change_tag
        if parent_folder_id is not None:
            notes.move_folder(
                folder.id,
                parent_id=parent_folder_id,
                expected_change_tag=change_tag,
            )
    except NoteRevisionConflict:
        raise ToolError(
            "The folder changed since it was listed. "
            "Call get_note_folders again and retry."
        )
    except (NotesError, ValueError) as error:
        raise ToolError(f"Could not update the folder: {error}")
    try:
        return folder_to_dict(find_folder_by_id(notes, folder.id))
    except ToolError:
        return {
            "id": folder.id,
            "name": name if name is not None else folder.name or folder.id,
            "parent_id": (
                parent_folder_id
                if parent_folder_id is not None
                else folder.parent_id
            ),
            "has_subfolders": folder.has_subfolders,
            "is_trash": False,
        }


def delete_note_folder(folder_id: FolderId) -> FolderDict:
    """Permanently delete one of the user's empty Notes folders.

    The folder must be empty: iCloud refuses to delete a folder that still
    holds notes or subfolders, so move or delete its contents first — deleting
    the folder never deletes notes itself. Unlike notes, a deleted folder does
    NOT go to Recently Deleted: this cannot be undone. The Recently Deleted
    folder can never be deleted. Always confirm with the user which folder to
    delete before calling this.
    """
    notes = login().notes
    folder = find_folder_by_id(notes, folder_id)
    if folder.id == TRASH_FOLDER_ID:
        raise ToolError("The Recently Deleted folder cannot be deleted.")
    if folder.record_change_tag is None:
        raise ToolError("This folder cannot be deleted (no revision found).")
    try:
        notes.delete_folder(
            folder.id,
            expected_change_tag=folder.record_change_tag,
            confirm_empty=True,
        )
    except NoteRevisionConflict:
        raise ToolError(
            "The folder changed since it was listed. "
            "Call get_note_folders again and retry."
        )
    except (NotesError, ValueError) as error:
        raise ToolError(f"Could not delete the folder: {error}")
    return folder_to_dict(folder)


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


def read_note(note_id: NoteId) -> NoteDict:
    """Read a note's full plain-text content, title, and folder.

    Password-locked notes cannot be read: ask the user to unlock the note in the
    Notes app first. The 'attachments' field lists the note's attachments
    (images, files, scans) with the 'id' values download_note_attachment needs;
    attachment content itself is not included in 'text'.
    """
    note = _get_note(note_id, with_attachments=True)
    return note_to_dict(note)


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
    pinned: Annotated[bool | None, Field(
        description=(
            "true to pin the note to the top of its folder in the Notes app, "
            "false to unpin it, or null to leave the pin state unchanged."
        ),
    )] = None,
    add_tags: Annotated[list[str] | None, Field(
        description=(
            "Hashtags to add to the note, with or without the leading '#' "
            "(letters, digits, hyphens and underscores only), e.g. [\"receipts\"]. "
            "Null to leave the note's tags unchanged."
        ),
    )] = None,
    remove_tags: Annotated[list[str] | None, Field(
        description=(
            "Hashtags already on the note to remove, with or without the leading "
            "'#'. Null to leave the note's tags unchanged."
        ),
    )] = None,
) -> NoteDict:
    """Change a note's title, body text, pin state and/or hashtags in one call.

    The whole note body is replaced when 'text' is passed, so read_note the note
    first and give the full new text. Title/text edits flatten the note to plain
    text: notes with attachments, checklists, tables or scans, locked notes, and
    notes in Recently Deleted cannot be edited. Pinning and tags use separate
    iCloud writes after the text update; if one of them fails, the error says
    which earlier changes were already saved. Confirm with the user before
    changing a note they didn't explicitly describe.
    """
    if title is None and text is None and pinned is None \
            and add_tags is None and remove_tags is None:
        raise ToolError("Pass a new title, text, pinned, add_tags, or remove_tags.")
    notes = login().notes
    note = _get_note(note_id)
    if note.record_change_tag is None:
        raise ToolError("This note cannot be edited (no revision found).")
    change_tag = note.record_change_tag
    done: list[str] = []
    try:
        if title is not None or text is not None:
            if text is None:
                if note.text is None:
                    raise ToolError(
                        "Could not read this note's current text, so it cannot be "
                        "edited in place. Pass the full new text instead."
                    )
                text = note.text
            if title is None:
                title = note.title or ""
            result = notes.update_note(
                note_id,
                title=title,
                text=text,
                expected_change_tag=change_tag,
            )
            change_tag = result.record_change_tag
            done.append("the text was updated")
        if pinned is not None:
            notes.set_note_pinned(
                note_id, pinned=pinned, expected_change_tag=change_tag
            )
            done.append("the note was pinned" if pinned else "the note was unpinned")
        for tag in remove_tags or ():
            result = notes.remove_note_tag(
                note_id, tag=tag, expected_change_tag=change_tag
            )
            change_tag = result.record_change_tag
            done.append(f"tag '{tag}' was removed")
        for tag in add_tags or ():
            result = notes.add_note_tag(
                note_id, tag=tag, expected_change_tag=change_tag
            )
            change_tag = result.record_change_tag
            done.append(f"tag '{tag}' was added")
    except NoteRevisionConflict:
        raise ToolError(
            "The note changed since it was read. Call read_note again and retry the edit."
        )
    except ToolError:
        raise
    except (NotesError, ValueError) as error:
        saved = f"Changes already saved: {'; '.join(done)}. " if done else ""
        raise ToolError(f"{saved}The note could not be edited further: {error}")
    return note_to_dict(_get_note(note_id))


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


def set_checklist_item(
    note_id: NoteId,
    item: Annotated[int, Field(
        ge=1,
        description=(
            "Which checklist line to change: its position counting checklist "
            "items in the note from the top, starting at 1. The note's title is "
            "not counted. read_note shows the note's lines in order."
        ),
    )],
    checked: Annotated[bool, Field(
        description="true to tick the item off, false to mark it not done.",
    )],
) -> NoteDict:
    """Tick or untick one item of a checklist note, keeping the rest of the note.

    Unlike edit_note this preserves the note's checklist formatting: only the
    one item's done state changes. Notes in Recently Deleted and locked notes
    cannot be changed. Confirm with the user which item they mean before
    calling this, since only its position identifies it. Returns the updated
    note's details.
    """
    notes = login().notes
    note = _get_note(note_id)
    if note.record_change_tag is None:
        raise ToolError("This note cannot be edited (no revision found).")
    try:
        notes.set_checklist_item(
            note_id,
            item=item,
            checked=checked,
            expected_change_tag=note.record_change_tag,
        )
    except NoteRevisionConflict:
        raise ToolError(
            "The note changed since it was read. Call read_note again and retry."
        )
    except (NotesError, ValueError) as error:
        raise ToolError(f"Could not update the checklist item: {error}")
    return note_to_dict(_get_note(note_id))


def export_note(
    note_id: NoteId,
    path: Annotated[str | None, Field(
        description=(
            "A directory path on this computer to export the note into, e.g. "
            "\"/Users/me/Desktop\". The note is written there as an HTML file "
            "and its attachments are downloaded next to it. Pass null to get "
            "the note's HTML back directly without writing any file."
        ),
    )] = None,
) -> str:
    """Render a note to HTML, returning the markup or saving it to a folder.

    With no 'path', returns the note rendered as an HTML fragment: formatting,
    checklists and tables are kept, but attachments are only referenced, not
    downloaded. With a directory 'path', writes a full standalone HTML file
    plus the note's attachments into it and returns the generated file's path.
    Locked notes cannot be rendered — ask the user to unlock them first.
    Get note_id from get_notes. This only reads the note; it never changes it.
    """
    notes = login().notes
    try:
        if path is None:
            html = notes.render_note(note_id)
            if not html:
                raise ToolError("This note could not be rendered to HTML.")
            return html
        return notes.export_note(note_id, output_dir=path)
    except NoteNotFound:
        raise ToolError(
            f"Note '{note_id}' not found. "
            "Call get_notes for the available note IDs."
        )
    except ToolError:
        raise
    except (NotesError, OSError) as error:
        raise ToolError(f"Could not export the note: {error}")


def download_note_attachment(
    note_id: NoteId,
    attachment_id: Annotated[str, Field(
        description=(
            "ID of one of the note's attachments, exactly as it appears in the "
            "'id' field of the 'attachments' list returned by read_note."
        ),
    )],
    path: Annotated[str, Field(
        description=(
            "Directory on this computer to download the attachment into, e.g. "
            "\"/Users/me/Downloads\". The file keeps its own filename."
        ),
    )],
) -> AttachmentDownloadDict:
    """Download one attachment (image, file, scan) from a note to this computer.

    read_note lists a note's attachments with their 'id' and 'filename'; pass
    the 'id' of the one to save. Returns the local path of the downloaded
    file. This only reads the note; it never changes it. Attachment downloads
    are not supported for locked notes.
    """
    notes = login().notes
    note = _get_note(note_id, with_attachments=True)
    attachments = note.attachments or []
    match = next((att for att in attachments if att.id == attachment_id), None)
    if match is None:
        available = ", ".join(
            f"{att.id} ({att.filename or 'unnamed'})" for att in attachments
        ) or "none — this note has no attachments"
        raise ToolError(
            f"Attachment '{attachment_id}' not found on this note. "
            f"Available attachments: {available}."
        )
    try:
        saved = notes.download_attachment_to(match, path)
    except (NotesError, OSError) as error:
        raise ToolError(f"Could not download the attachment: {error}")
    return {
        "attachment_id": match.id,
        "filename": match.filename,
        "path": saved,
    }


def _get_note(note_id: str, *, with_attachments: bool = False):
    """Fetch a note by ID, mapping pyicloud errors to tool errors."""
    try:
        return login().notes.get(note_id, with_attachments=with_attachments)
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


TOOLS = (
    get_note_folders,
    create_note_folder,
    update_note_folder,
    delete_note_folder,
    get_notes,
    read_note,
    add_note,
    edit_note,
    set_checklist_item,
    export_note,
    download_note_attachment,
    move_note,
    delete_note,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
