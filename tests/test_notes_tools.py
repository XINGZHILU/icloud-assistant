"""Notes tools, called through MCP against a fake iCloud."""
import json
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pyicloud.services.notes.exceptions import (
    NoteLockedError,
    NoteNotFound,
    NoteRevisionConflict,
    NotesError,
)
from pyicloud.services.notes.models.dto import (
    Attachment,
    Note,
    NoteFolder,
    NoteSummary,
)
from pyicloud.services.notes.models.write import (
    NotePinResult,
    NoteTagResult,
    NoteWriteResult,
)

from conftest import ToolCallError
import icloud_assistant.notes.tools as tools
from icloud_assistant.notes.folders import TRASH_FOLDER_ID
from icloud_assistant.server import mcp

pytestmark = pytest.mark.anyio


@pytest.fixture
def call():
    """Same as conftest's `call`, but the tool name isn't bound to `name` —
    some notes tools take a `name` argument of their own."""
    async def _call(tool_name: str, **arguments):
        async with create_connected_server_and_client_session(mcp) as client:
            result = await client.call_tool(tool_name, arguments)
        if result.isError:
            raise ToolCallError(result.content[0].text)
        data = result.structuredContent
        if data is None:  # tools typed `-> dict` only return JSON text
            data = json.loads(result.content[0].text)
        elif isinstance(data, dict) and set(data) == {"result"}:
            data = data["result"]  # list results are wrapped by the SDK
        return data
    return _call


class FakeNotes:
    """An in-memory stand-in for pyicloud's NotesService.

    Notes and folders are stored as plain dicts; the service methods return
    the same frozen pydantic models the real service does. Every mutating call
    bumps the record's change tag, and a stale ``expected_change_tag`` raises
    ``NoteRevisionConflict`` — which also verifies the tools chain revisions
    correctly across multi-step calls like edit_note.
    """

    def __init__(self):
        self.folders_store: dict[str, dict] = {}
        self.notes_store: dict[str, dict] = {}
        self.pinned: dict[str, bool] = {}
        self.tags: dict[str, list[str]] = {}
        self.checklists: dict[str, list[bool]] = {}
        self.pin_calls: list[tuple] = []
        self.checklist_calls: list[tuple] = []
        self._tag = 0

    def _next_tag(self) -> str:
        self._tag += 1
        return f"tag-{self._tag}"

    # --- test helpers --------------------------------------------------------

    def add_folder(self, name, folder_id=None, parent_id=None) -> str:
        folder_id = folder_id or str(uuid4())
        self.folders_store[folder_id] = {
            "id": folder_id,
            "name": name,
            "parent_id": parent_id,
            "tag": self._next_tag(),
        }
        return folder_id

    def add_note(self, title="Note", text="Body", folder_id=None, is_deleted=False,
                 is_locked=False, tags=(), checklist=None, attachments=None) -> str:
        note_id = f"note-{uuid4()}"
        self.notes_store[note_id] = {
            "id": note_id,
            "title": title,
            "text": text,
            "folder_id": folder_id,
            "is_deleted": is_deleted,
            "is_locked": is_locked,
            "attachments": attachments,
            "tag": self._next_tag(),
        }
        self.tags[note_id] = list(tags)
        if checklist is not None:
            self.checklists[note_id] = list(checklist)
        return note_id

    # --- listing -------------------------------------------------------------

    def folders(self):
        parents = {f["parent_id"] for f in self.folders_store.values()}
        return [
            NoteFolder(
                id=f["id"],
                name=f["name"],
                parent_id=f["parent_id"],
                has_subfolders=f["id"] in parents,
                count=None,
                record_change_tag=f["tag"],
            )
            for f in self.folders_store.values()
        ]

    def _summary(self, record) -> NoteSummary:
        return NoteSummary(
            id=record["id"],
            title=record["title"],
            snippet=(record["text"] or "")[:60] or None,
            modified_at=None,
            folder_id=record["folder_id"],
            folder_name=self._folder_name(record["folder_id"]),
            is_deleted=record["is_deleted"],
            is_locked=record["is_locked"],
        )

    def _folder_name(self, folder_id):
        folder = self.folders_store.get(folder_id or "")
        return folder["name"] if folder else None

    def recents(self, *, limit=50):
        return [
            self._summary(n) for n in list(self.notes_store.values())[-limit:]
        ]

    def in_folder(self, folder_id, *, limit=None):
        return [
            self._summary(n)
            for n in self.notes_store.values()
            if n["folder_id"] == folder_id
        ][:limit]

    def get(self, note_id, *, with_attachments=False, password=None):
        record = self.notes_store.get(note_id)
        if record is None:
            raise NoteNotFound(f"Note not found: {note_id}")
        if record["is_locked"]:
            raise NoteLockedError("The note is locked.")
        return Note(
            **self._summary(record).model_dump(),
            text=record["text"],
            attachments=record["attachments"] if with_attachments else None,
            record_change_tag=record["tag"],
        )

    def _require(self, note_id, expected_change_tag):
        record = self.notes_store.get(note_id)
        if record is None:
            raise NoteNotFound(f"Note not found: {note_id}")
        if record["tag"] != expected_change_tag:
            raise NoteRevisionConflict("The note's revision changed.")
        return record

    # --- note writes ----------------------------------------------------------

    def create_note(self, title, text="", *, folder_id):
        note_id = self.add_note(title=title, text=text, folder_id=folder_id)
        return NoteWriteResult(
            id=note_id, record_change_tag=self.notes_store[note_id]["tag"]
        )

    def update_note(self, note_id, *, title, text, expected_change_tag):
        record = self._require(note_id, expected_change_tag)
        record["title"], record["text"] = title, text
        record["tag"] = self._next_tag()
        return NoteWriteResult(id=note_id, record_change_tag=record["tag"])

    def move_note(self, note_id, *, folder_id, expected_change_tag):
        record = self._require(note_id, expected_change_tag)
        record["folder_id"] = folder_id
        record["tag"] = self._next_tag()
        return NoteWriteResult(id=note_id, record_change_tag=record["tag"])

    def trash_note(self, note_id, *, expected_change_tag):
        record = self._require(note_id, expected_change_tag)
        record["folder_id"] = TRASH_FOLDER_ID
        record["is_deleted"] = True
        record["tag"] = self._next_tag()
        return NoteWriteResult(id=note_id, record_change_tag=record["tag"])

    def restore_note(self, note_id, *, folder_id, expected_change_tag):
        record = self._require(note_id, expected_change_tag)
        record["folder_id"] = folder_id
        record["is_deleted"] = False
        record["tag"] = self._next_tag()
        return NoteWriteResult(id=note_id, record_change_tag=record["tag"])

    def set_note_pinned(self, note_id, *, pinned, expected_change_tag):
        self._require(note_id, expected_change_tag)  # pin writes a side record:
        self.pinned[note_id] = pinned                # the note tag doesn't move
        self.pin_calls.append((note_id, pinned))
        return NotePinResult(id=note_id, pinned=pinned, changed=True)

    @staticmethod
    def _label(tag):
        label = tag.removeprefix("#")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", label):
            raise ValueError("Invalid Notes tag")
        return label

    def add_note_tag(self, note_id, *, tag, expected_change_tag):
        label = self._label(tag)
        record = self._require(note_id, expected_change_tag)
        existing = self.tags.setdefault(note_id, [])
        if label.lower() in {t.lower() for t in existing}:
            return NoteTagResult(
                id=note_id, record_change_tag=record["tag"],
                tag_id=f"Tag/{label}", changed=False,
            )
        existing.append(label)
        record["tag"] = self._next_tag()
        return NoteTagResult(
            id=note_id, record_change_tag=record["tag"],
            tag_id=f"Tag/{label}", changed=True,
        )

    def remove_note_tag(self, note_id, *, tag, expected_change_tag):
        label = self._label(tag)
        record = self._require(note_id, expected_change_tag)
        existing = self.tags.setdefault(note_id, [])
        matches = [t for t in existing if t.lower() == label.lower()]
        if len(matches) != 1:
            raise NotesError("Expected exactly one matching tag on the note")
        existing.remove(matches[0])
        record["tag"] = self._next_tag()
        return NoteTagResult(
            id=note_id, record_change_tag=record["tag"],
            tag_id=f"Tag/{matches[0]}", changed=True,
        )

    def set_checklist_item(self, note_id, *, item, checked, expected_change_tag):
        record = self._require(note_id, expected_change_tag)
        items = self.checklists.get(note_id)
        if items is None or isinstance(item, bool) or not 1 <= item <= len(items):
            raise ValueError("Checklist item number does not exist")
        items[item - 1] = checked
        record["tag"] = self._next_tag()
        self.checklist_calls.append((note_id, item, checked))
        return NoteWriteResult(id=note_id, record_change_tag=record["tag"])

    # --- folders --------------------------------------------------------------

    def _folder(self, folder_id, expected_change_tag):
        folder = self.folders_store.get(folder_id)
        if folder is None:
            raise NotesError("The requested Notes folder is not available")
        if folder["tag"] != expected_change_tag:
            raise NoteRevisionConflict("The folder's revision changed.")
        return folder

    def create_folder(self, name, *, parent_id=None):
        if parent_id == TRASH_FOLDER_ID or (
            parent_id is not None and parent_id not in self.folders_store
        ):
            raise NotesError("The requested Notes folder is not available")
        folder_id = self.add_folder(name, parent_id=parent_id)
        return NoteWriteResult(
            id=folder_id, record_change_tag=self.folders_store[folder_id]["tag"]
        )

    def rename_folder(self, folder_id, name, *, expected_change_tag):
        folder = self._folder(folder_id, expected_change_tag)
        folder["name"] = name
        folder["tag"] = self._next_tag()
        return NoteWriteResult(id=folder_id, record_change_tag=folder["tag"])

    def move_folder(self, folder_id, *, parent_id, expected_change_tag):
        folder = self._folder(folder_id, expected_change_tag)
        folder["parent_id"] = parent_id
        folder["tag"] = self._next_tag()
        return NoteWriteResult(id=folder_id, record_change_tag=folder["tag"])

    def delete_folder(self, folder_id, *, expected_change_tag, confirm_empty=False):
        if not confirm_empty:
            raise ValueError("Folder deletion requires explicit confirmation")
        self._folder(folder_id, expected_change_tag)
        has_notes = any(
            n["folder_id"] == folder_id and not n["is_deleted"]
            for n in self.notes_store.values()
        )
        has_subfolders = any(
            f["parent_id"] == folder_id for f in self.folders_store.values()
        )
        if has_notes or has_subfolders:
            raise NotesError("The Notes folder is not empty")
        del self.folders_store[folder_id]
        return True

    # --- export / attachments -------------------------------------------------

    def render_note(self, note_id, **_kwargs):
        record = self.notes_store.get(note_id)
        if record is None:
            raise NoteNotFound(f"Note not found: {note_id}")
        return f"<h1>{record['title']}</h1><p>{record['text']}</p>"

    def export_note(self, note_id, output_dir, **_kwargs):
        html = self.render_note(note_id)
        target = Path(output_dir) / f"{note_id}.html"
        target.write_text(html)
        return str(target)

    def download_attachment_to(self, att, directory):
        if att.download_url is None:
            raise NotesError("Attachment does not expose a download URL.")
        target = Path(directory) / (att.filename or att.id)
        target.write_bytes(b"fake-attachment-bytes")
        return str(target)


@pytest.fixture
def notes(monkeypatch) -> FakeNotes:
    """Fake iCloud Notes, wired in wherever the tools call login()."""
    fake = FakeNotes()
    api = SimpleNamespace(notes=fake)
    monkeypatch.setattr(tools, "login", lambda: api)
    return fake


def make_attachment(**overrides) -> Attachment:
    fields = {
        "id": f"att-{uuid4()}",
        "filename": "photo.jpg",
        "uti": "public.jpeg",
        "size": 1024,
        "download_url": "https://icloud.example/asset",
        "preview_url": None,
        "thumbnail_url": None,
    }
    fields.update(overrides)
    return Attachment(**fields)


# --- get_note_folders ----------------------------------------------------------

async def test_get_note_folders_marks_trash_and_nesting(call, notes):
    parent = notes.add_folder("Work")
    notes.add_folder("Trips", parent_id=parent)
    notes.add_folder("Recently Deleted", folder_id=TRASH_FOLDER_ID)

    folders = {f["name"]: f for f in await call("get_note_folders")}

    assert folders["Work"]["has_subfolders"] is True
    assert folders["Trips"]["parent_id"] == parent
    assert folders["Recently Deleted"]["is_trash"] is True


# --- folder management ---------------------------------------------------------

async def test_create_note_folder_top_level_and_subfolder(call, notes):
    parent = notes.add_folder("Work")

    top = await call("create_note_folder", name="Projects")
    sub = await call("create_note_folder", name="Archive", parent_folder_id=parent)

    assert notes.folders_store[top["id"]]["parent_id"] is None
    assert notes.folders_store[sub["id"]]["parent_id"] == parent
    assert sub["parent_id"] == parent


async def test_create_note_folder_rejects_trash_and_unknown_parent(call, notes):
    notes.add_folder("Recently Deleted", folder_id=TRASH_FOLDER_ID)

    with pytest.raises(ToolCallError, match="Recently Deleted"):
        await call("create_note_folder", name="X", parent_folder_id=TRASH_FOLDER_ID)
    with pytest.raises(ToolCallError, match="get_note_folders"):
        await call("create_note_folder", name="X", parent_folder_id="Folder/nope")


async def test_update_note_folder_renames_and_moves_in_one_call(call, notes):
    folder_id = notes.add_folder("Old name")
    parent = notes.add_folder("Parent")

    updated = await call(
        "update_note_folder",
        folder_id=folder_id,
        name="New name",
        parent_folder_id=parent,
    )

    assert updated["name"] == "New name"
    assert updated["parent_id"] == parent


async def test_update_note_folder_needs_something_to_change(call, notes):
    folder_id = notes.add_folder("Work")
    with pytest.raises(ToolCallError, match="new name"):
        await call("update_note_folder", folder_id=folder_id)
    assert notes.folders_store[folder_id]["name"] == "Work"


async def test_update_note_folder_never_touches_trash_or_itself(call, notes):
    notes.add_folder("Recently Deleted", folder_id=TRASH_FOLDER_ID)
    folder_id = notes.add_folder("Work")

    with pytest.raises(ToolCallError, match="Recently Deleted"):
        await call("update_note_folder", folder_id=TRASH_FOLDER_ID, name="New")
    with pytest.raises(ToolCallError, match="Recently Deleted"):
        await call(
            "update_note_folder", folder_id=folder_id,
            parent_folder_id=TRASH_FOLDER_ID,
        )
    with pytest.raises(ToolCallError, match="itself"):
        await call("update_note_folder", folder_id=folder_id, parent_folder_id=folder_id)


async def test_delete_note_folder_removes_an_empty_folder(call, notes):
    folder_id = notes.add_folder("Empty")

    deleted = await call("delete_note_folder", folder_id=folder_id)

    assert deleted["name"] == "Empty"
    assert folder_id not in notes.folders_store


async def test_delete_note_folder_refuses_a_folder_with_notes(call, notes):
    folder_id = notes.add_folder("Full")
    notes.add_note(folder_id=folder_id)

    with pytest.raises(ToolCallError, match="not empty"):
        await call("delete_note_folder", folder_id=folder_id)
    assert folder_id in notes.folders_store


async def test_delete_note_folder_never_deletes_trash(call, notes):
    notes.add_folder("Recently Deleted", folder_id=TRASH_FOLDER_ID)

    with pytest.raises(ToolCallError, match="Recently Deleted"):
        await call("delete_note_folder", folder_id=TRASH_FOLDER_ID)
    assert TRASH_FOLDER_ID in notes.folders_store


# --- reading / adding notes ----------------------------------------------------

async def test_read_note_lists_attachment_ids(call, notes):
    attachment = make_attachment()
    note_id = notes.add_note(title="Scan", text="see attached", attachments=[attachment])

    note = await call("read_note", note_id=note_id)

    assert note["text"] == "see attached"
    assert note["has_attachments"] is True
    assert note["attachments"] == [
        {"id": attachment.id, "filename": "photo.jpg",
         "uti": "public.jpeg", "size": 1024}
    ]


async def test_add_and_read_back_a_note(call, notes):
    folder_id = notes.add_folder("Work")

    added = await call("add_note", folder_id=folder_id, title="Wifi", text="pw: x")
    read = await call("read_note", note_id=added["id"])

    assert read["title"] == "Wifi"
    assert read["text"] == "pw: x"
    assert read["folder_id"] == folder_id


# --- edit_note -----------------------------------------------------------------

async def test_edit_note_replaces_text_and_title(call, notes):
    note_id = notes.add_note(title="Old", text="old body")

    updated = await call("edit_note", note_id=note_id, title="New", text="new body")

    record = notes.notes_store[note_id]
    assert (record["title"], record["text"]) == ("New", "new body")
    assert updated["title"] == "New"


async def test_edit_note_pins_unpins_and_manages_tags(call, notes):
    note_id = notes.add_note(tags=["old_tag", "keep"])

    await call(
        "edit_note",
        note_id=note_id,
        pinned=True,
        add_tags=["receipts", "#home-2026"],
        remove_tags=["old_tag"],
    )

    assert notes.pin_calls == [(note_id, True)]
    assert sorted(notes.tags[note_id]) == ["home-2026", "keep", "receipts"]


async def test_edit_note_text_tags_and_pin_chain_the_revision(call, notes):
    """All the sub-writes must see the note's newest revision to succeed."""
    note_id = notes.add_note(text="before")

    await call(
        "edit_note", note_id=note_id, text="after", pinned=False, add_tags=["x"]
    )

    record = notes.notes_store[note_id]
    assert record["text"] == "after"
    assert notes.pinned[note_id] is False
    assert notes.tags[note_id] == ["x"]


async def test_edit_note_reports_what_was_saved_when_a_later_step_fails(call, notes, monkeypatch):
    note_id = notes.add_note(text="before")
    monkeypatch.setattr(
        notes, "set_note_pinned",
        lambda *a, **k: (_ for _ in ()).throw(NotesError("pin not allowed")),
    )

    with pytest.raises(ToolCallError, match="already saved"):
        await call("edit_note", note_id=note_id, text="after", pinned=True)
    assert notes.notes_store[note_id]["text"] == "after"  # the first write stuck


async def test_edit_note_tag_errors(call, notes):
    note_id = notes.add_note(tags=["mine"])

    with pytest.raises(ToolCallError, match="edited further"):
        await call("edit_note", note_id=note_id, add_tags=["not a tag!"])
    with pytest.raises(ToolCallError, match="edited further"):
        await call("edit_note", note_id=note_id, remove_tags=["absent"])
    assert notes.tags[note_id] == ["mine"]


async def test_edit_note_still_needs_a_change(call, notes):
    note_id = notes.add_note()
    with pytest.raises(ToolCallError):
        await call("edit_note", note_id=note_id)


async def test_edit_note_missing_note(call, notes):
    with pytest.raises(ToolCallError, match="not found"):
        await call("edit_note", note_id="note-nope", text="x")


# --- set_checklist_item ---------------------------------------------------------

async def test_set_checklist_item_ticks_one_line(call, notes):
    note_id = notes.add_note(text="Shopping", checklist=[True, False, False])

    await call("set_checklist_item", note_id=note_id, item=2, checked=True)

    assert notes.checklists[note_id] == [True, True, False]
    assert notes.checklist_calls == [(note_id, 2, True)]


async def test_set_checklist_item_bounds(call, notes):
    note_id = notes.add_note(checklist=[False])
    plain = notes.add_note()  # no checklist lines at all

    with pytest.raises(ToolCallError, match="checklist item"):
        await call("set_checklist_item", note_id=note_id, item=2, checked=True)
    with pytest.raises(ToolCallError, match="checklist item"):
        await call("set_checklist_item", note_id=plain, item=1, checked=False)


# --- export_note -----------------------------------------------------------------

async def test_export_note_returns_html_without_writing(call, notes):
    note_id = notes.add_note(title="Trip", text="pack the tent")

    html = await call("export_note", note_id=note_id)

    assert "<h1>Trip</h1>" in html
    assert "pack the tent" in html


async def test_export_note_writes_an_html_file(call, notes, tmp_path):
    note_id = notes.add_note(title="Trip", text="body")

    saved = await call("export_note", note_id=note_id, path=str(tmp_path))

    assert Path(saved).parent == tmp_path
    assert "<h1>Trip</h1>" in Path(saved).read_text()


async def test_export_note_unknown_note(call, notes):
    with pytest.raises(ToolCallError, match="not found"):
        await call("export_note", note_id="note-nope")


# --- download_note_attachment ---------------------------------------------------

async def test_download_note_attachment_saves_the_file(call, notes, tmp_path):
    attachment = make_attachment(filename="scan.pdf")
    note_id = notes.add_note(attachments=[attachment])

    result = await call(
        "download_note_attachment",
        note_id=note_id,
        attachment_id=attachment.id,
        path=str(tmp_path),
    )

    assert result["filename"] == "scan.pdf"
    assert Path(result["path"]).read_bytes() == b"fake-attachment-bytes"


async def test_download_note_attachment_lists_what_exists(call, notes, tmp_path):
    attachment = make_attachment(filename="a.png")
    note_id = notes.add_note(attachments=[attachment])

    with pytest.raises(ToolCallError, match="a.png"):
        await call(
            "download_note_attachment",
            note_id=note_id,
            attachment_id="att-missing",
            path=str(tmp_path),
        )


async def test_download_note_attachment_on_a_note_with_none(call, notes, tmp_path):
    note_id = notes.add_note()

    with pytest.raises(ToolCallError, match="no attachments"):
        await call(
            "download_note_attachment",
            note_id=note_id,
            attachment_id="att-x",
            path=str(tmp_path),
        )
