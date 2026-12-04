"""iCloud Drive tools, called through MCP against a fake iCloud Drive."""
import os
from types import SimpleNamespace

import pytest
from pyicloud.exceptions import PyiCloudAPIResponseException
from pyicloud.services.drive import DriveNode

import icloud_assistant.drive.tools as drive_tools
from conftest import ToolCallError

pytestmark = pytest.mark.anyio

ZONE = "com.apple.CloudDocs"
ROOT_ID = f"FOLDER::{ZONE}::root"        # pyicloud's CLOUD_DOCS_ZONE_ID_ROOT
TRASH_ID = f"FOLDER::{ZONE}::TRASH_ROOT"  # pyicloud's CLOUD_DOCS_ZONE_ID_TRASH


def _file(name, content=b"", **extra):
    """A raw item dict for a file, as drive.get_node_data returns it."""
    base, dot, ext = name.rpartition(".")
    data = {
        "drivewsid": f"FILE::{ZONE}::{name}",
        "docwsid": f"doc::{name}",
        "zone": ZONE,
        "type": "FILE",
        "name": base if dot else name,
        "etag": f"etag::{name}",
        "size": len(content),
        "dateModified": "2026-01-02T10:00:00Z",
        "dateChanged": "2026-01-03T10:00:00Z",
        "lastOpenTime": "2026-01-04T10:00:00Z",
        "_content": content,  # fake-only: what get_file hands back
    }
    if dot:
        data["extension"] = ext
    data.update(extra)
    return data


def _folder(name, drivewsid=None, **extra):
    """A raw item dict for a folder, as drive.get_node_data returns it."""
    data = {
        "drivewsid": drivewsid or f"FOLDER::{ZONE}::{name}",
        "docwsid": f"docws::{name}",
        "zone": ZONE,
        "type": "FOLDER",
        "etag": f"etag::{name}",
        "items": [],
    }
    if name is not None:
        data["name"] = name
    data.update(extra)
    return data


class FakeDriveService:
    """An in-memory stand-in for pyicloud's DriveService.

    Items live in a tree of raw dicts; every node the tools see is a real
    ``DriveNode`` built over those dicts, so node attributes, path lookups and
    write methods behave exactly as they do against iCloud.
    """

    def __init__(self):
        self.store: dict[str, dict] = {}     # drivewsid -> raw item dict
        self.docws: dict[str, dict] = {}     # docwsid   -> raw item dict
        self.parent_of: dict[str, dict] = {}  # drivewsid -> parent folder dict
        self.uploads: list[str] = []
        self.refreshed: list[str] = []
        self._keep(_folder(None, drivewsid=ROOT_ID, docwsid="docws::root"))
        self._keep(_folder(None, drivewsid=TRASH_ID, type="TRASH", docwsid="docws::trash"))
        self._root = None
        self._trash = None

    # -- test-side helpers ---------------------------------------------------

    def _keep(self, data):
        self.store[data["drivewsid"]] = data
        if "docwsid" in data:
            self.docws[data["docwsid"]] = data
        return data

    def _adopt(self, data, parent):
        parent["items"].append(data)
        self.parent_of[data["drivewsid"]] = parent
        return data

    def add_folder(self, name, parent=None, **extra):
        return self._adopt(
            self._keep(_folder(name, **extra)),
            parent or self.store[ROOT_ID],
        )

    def add_file(self, name, content=b"", parent=None, **extra):
        return self._adopt(
            self._keep(_file(name, content, **extra)),
            parent or self.store[ROOT_ID],
        )

    def add_to_trash(self, name, content=b"", **extra):
        extra.setdefault("restorePath", f"/{name}")
        return self.add_file(name, content, parent=self.store[TRASH_ID], **extra)

    def _path_of(self, data):
        names = []
        node = data
        while node is not None and node["drivewsid"] not in {ROOT_ID, TRASH_ID}:
            names.append(node.get("name") or node["drivewsid"])
            node = self.parent_of.get(node["drivewsid"])
        return "/" + "/".join(reversed(names))

    def _reparent(self, data, dest):
        old = self.parent_of.get(data["drivewsid"])
        if old is not None and data in old["items"]:
            old["items"].remove(data)
        dest["items"].append(data)
        self.parent_of[data["drivewsid"]] = dest

    # -- the DriveService API ------------------------------------------------

    @property
    def root(self):
        if self._root is None:
            self.refresh_root()
        return self._root

    @property
    def trash(self):
        if self._trash is None:
            self.refresh_trash()
        return self._trash

    def refresh_root(self):
        self.refreshed.append("root")
        self._root = DriveNode(self, self.get_node_data(ROOT_ID))

    def refresh_trash(self):
        self.refreshed.append("trash")
        self._trash = DriveNode(self, self.get_node_data(TRASH_ID))

    def __getattr__(self, attr):
        return getattr(self.root, attr)

    def __getitem__(self, key):
        return self.root[key]

    def _copy(self, data):
        out = {
            key: value for key, value in data.items()
            if not key.startswith("_") and key != "items"
        }
        if "items" in data:
            out["items"] = [self._copy(child) for child in data["items"]]
        return out

    def get_node_data(self, drivewsid, share_id=None):
        data = self.store.get(drivewsid)
        if data is None:
            raise PyiCloudAPIResponseException("Item not found", 404)
        return self._copy(data)

    def get_file(self, file_id, zone=ZONE, **kwargs):
        return SimpleNamespace(content=self.docws[file_id].get("_content", b""))

    def send_file(self, folder_id, file_object, zone=ZONE, **kwargs):
        folder = self.docws[folder_id]
        name = os.path.basename(file_object.name)
        data = self._keep(_file(name, file_object.read()))
        self.uploads.append(name)
        self._adopt(data, folder)
        return None

    def create_folders(self, parent, name):
        return self._adopt(self._keep(_folder(name)), self.store[parent]) and {}

    def rename_items(self, node_id, etag, name, **kwargs):
        data = self.store[node_id]
        base, dot, ext = name.rpartition(".")
        if data.get("type") == "FILE" and dot:
            data["name"], data["extension"] = base, ext
        else:
            data["name"] = name
            data.pop("extension", None)
        data["etag"] = f"{etag}:renamed"
        return {}

    def move_items_to_trash(self, node_id, etag, **kwargs):
        data = self.store[node_id]
        restore_path = self._path_of(data)
        self._reparent(data, self.store[TRASH_ID])
        data["restorePath"] = restore_path
        return {}

    def recover_items_from_trash(self, node_id, etag):
        # The real service restores the original path; the fake drops it in root.
        data = self.store[node_id]
        self._reparent(data, self.store[ROOT_ID])
        data.pop("restorePath", None)
        return {}

    def move_nodes_to_node(self, nodes, destination, **kwargs):
        dest = self.store[destination.data["drivewsid"]]
        for node in nodes:
            self._reparent(self.store[node.data["drivewsid"]], dest)
        return {}


@pytest.fixture
def drive(monkeypatch) -> FakeDriveService:
    """Fake iCloud Drive, wired in wherever the tools call login()."""
    fake = FakeDriveService()
    api = SimpleNamespace(drive=fake)
    monkeypatch.setattr(drive_tools, "login", lambda: api)
    return fake


# --- list_drive_items ---------------------------------------------------------

async def test_list_root_children(call, drive):
    drive.add_folder("Documents")
    drive.add_file("todo.txt", b"hi")

    items = await call("list_drive_items")

    assert [item["name"] for item in items] == ["Documents", "todo.txt"]
    folder, file_ = items
    assert folder["type"] == "folder" and folder["size"] is None
    assert file_["type"] == "file" and file_["size"] == 2
    assert file_["id"].startswith("FILE::") and file_["in_trash"] is False


async def test_list_folder_by_path_and_id(call, drive):
    docs = drive.add_folder("Documents")
    drive.add_file("report.pdf", b"%PDF", parent=docs)

    by_path = await call("list_drive_items", path="Documents")
    by_id = await call("list_drive_items", folder_id=docs["drivewsid"])

    assert [item["name"] for item in by_path] == ["report.pdf"]
    assert by_path == by_id


async def test_list_trash(call, drive):
    drive.add_to_trash("old.txt", b"x")

    items = await call("list_drive_items", in_trash=True)

    assert [item["name"] for item in items] == ["old.txt"]
    assert items[0]["in_trash"] is True


# --- get_drive_item ------------------------------------------------------------

async def test_get_item_details(call, drive):
    docs = drive.add_folder("Documents")
    file_ = drive.add_file("report.pdf", b"%PDF", parent=docs)

    by_path = await call("get_drive_item", path="Documents/report.pdf")
    by_id = await call("get_drive_item", item_id=file_["drivewsid"])

    for item in (by_path, by_id):
        assert item["id"] == file_["drivewsid"]
        assert item["name"] == "report.pdf"
        assert item["type"] == "file"
        assert item["size"] == 4
        assert item["date_modified"] == "2026-01-02T10:00:00"
        assert item["date_changed"] == "2026-01-03T10:00:00"
        assert item["date_last_open"] == "2026-01-04T10:00:00"
        assert item["in_trash"] is False


async def test_get_item_missing(call, drive):
    with pytest.raises(ToolCallError, match="list_drive_items"):
        await call("get_drive_item", path="Documents/nope.txt")
    with pytest.raises(ToolCallError, match="list_drive_items"):
        await call("get_drive_item", item_id=f"FILE::{ZONE}::nope")


# --- read_drive_file ------------------------------------------------------------

async def test_read_text_file(call, drive):
    drive.add_file("notes.txt", b"hello iCloud")

    result = await call("read_drive_file", path="notes.txt")

    assert result["text"] == "hello iCloud"
    assert result["size"] == 12


async def test_read_binary_file_asks_for_save_to(call, drive):
    drive.add_file("pic.png", b"\x89PNG\x00\xff")

    with pytest.raises(ToolCallError, match="save_to"):
        await call("read_drive_file", path="pic.png")


async def test_read_file_saved_to_disk(call, drive, tmp_path):
    drive.add_file("pic.png", b"\x89PNG\x00")
    target = tmp_path / "downloads" / "pic.png"

    result = await call("read_drive_file", path="pic.png", save_to=str(target))

    assert target.read_bytes() == b"\x89PNG\x00"
    assert result["saved_to"] == str(target)
    assert result["size"] == 5


async def test_read_folder_fails(call, drive):
    drive.add_folder("Documents")

    with pytest.raises(ToolCallError, match="not a file"):
        await call("read_drive_file", path="Documents")


# --- upload_drive_file -----------------------------------------------------------

async def test_upload_into_folder(call, drive, tmp_path):
    docs = drive.add_folder("Documents")
    local = tmp_path / "cv.txt"
    local.write_text("resume")

    item = await call("upload_drive_file", local_path=str(local), folder_path="Documents")

    assert item["name"] == "cv.txt" and item["type"] == "file"
    assert docs["items"][0]["_content"] == b"resume"
    assert drive.uploads == ["cv.txt"]


async def test_upload_defaults_to_root(drive, tmp_path):
    # Called directly: the `call` fixture's own `name` argument collides with
    # this tool's `name` parameter.
    local = tmp_path / "x.bin"
    local.write_bytes(b"1")

    item = drive_tools.upload_drive_file(local_path=str(local), name="renamed.bin")

    assert item["name"] == "renamed.bin"
    assert [c["name"] for c in drive.store[ROOT_ID]["items"]] == ["renamed"]


async def test_upload_refuses_to_overwrite_by_default(call, drive, tmp_path):
    docs = drive.add_folder("Documents")
    drive.add_file("report.pdf", b"old", parent=docs)
    local = tmp_path / "report.pdf"
    local.write_bytes(b"new")

    with pytest.raises(ToolCallError, match="overwrite"):
        await call("upload_drive_file", local_path=str(local), folder_path="Documents")

    assert docs["items"][0]["_content"] == b"old"  # untouched
    assert drive.uploads == []


async def test_upload_overwrite_moves_the_old_file_to_trash(call, drive, tmp_path):
    docs = drive.add_folder("Documents")
    drive.add_file("report.pdf", b"old", parent=docs)
    local = tmp_path / "report.pdf"
    local.write_bytes(b"new")

    item = await call(
        "upload_drive_file", local_path=str(local),
        folder_path="Documents", overwrite=True,
    )

    assert item["name"] == "report.pdf"
    assert [c["_content"] for c in docs["items"]] == [b"new"]
    assert [c["_content"] for c in drive.store[TRASH_ID]["items"]] == [b"old"]


async def test_upload_missing_local_file(call, drive):
    with pytest.raises(ToolCallError, match="No local file"):
        await call("upload_drive_file", local_path="/definitely/not/here.bin")


# --- rename_drive_item ------------------------------------------------------------

async def test_rename(call, drive):
    file_ = drive.add_file("draft.txt", b"x")

    renamed = await call("rename_drive_item", path="draft.txt", new_name="final.txt")

    assert renamed["name"] == "final.txt"
    assert drive.store[file_["drivewsid"]]["name"] == "final"


# --- move_drive_items ---------------------------------------------------------------

async def test_move_items_into_folder(call, drive):
    docs = drive.add_folder("Documents")
    archive = drive.add_folder("Archive")
    drive.add_file("a.txt", b"a", parent=docs)
    drive.add_file("b.txt", b"b", parent=docs)

    moved = await call(
        "move_drive_items",
        paths=["Documents/a.txt", "Documents/b.txt"],
        destination="Archive",
    )

    assert {item["name"] for item in moved} == {"a.txt", "b.txt"}
    assert docs["items"] == []
    assert sorted(c["name"] for c in archive["items"]) == ["a", "b"]


async def test_move_into_trash_is_rejected(call, drive):
    drive.add_file("a.txt", b"a")

    with pytest.raises(ToolCallError, match="delete_drive_item"):
        await call("move_drive_items", paths=["a.txt"], destination=TRASH_ID)


# --- create_drive_folder -------------------------------------------------------------

async def test_create_folder(call, drive):
    docs = drive.add_folder("Documents")

    folder = await call("create_drive_folder", path="Documents/New Project")

    assert folder["name"] == "New Project" and folder["type"] == "folder"
    assert [c["name"] for c in docs["items"]] == ["New Project"]


async def test_create_folder_at_root(call, drive):
    folder = await call("create_drive_folder", path="Scratch")

    assert folder["name"] == "Scratch"
    assert [c["name"] for c in drive.store[ROOT_ID]["items"]] == ["Scratch"]


async def test_create_folder_with_existing_or_missing_parent(call, drive):
    drive.add_folder("Documents")

    with pytest.raises(ToolCallError, match="already contains"):
        await call("create_drive_folder", path="Documents")
    with pytest.raises(ToolCallError, match="No item named"):
        await call("create_drive_folder", path="Nowhere/sub")


# --- delete_drive_item ------------------------------------------------------------------

async def test_delete_moves_item_to_recently_deleted(call, drive):
    docs = drive.add_folder("Documents")
    file_ = drive.add_file("old.txt", b"x", parent=docs)

    deleted = await call("delete_drive_item", path="Documents/old.txt")

    assert deleted["name"] == "old.txt" and deleted["in_trash"] is True
    assert docs["items"] == []
    assert [c["name"] for c in drive.store[TRASH_ID]["items"]] == ["old"]
    assert drive.store[file_["drivewsid"]]["restorePath"] == "/Documents/old"


async def test_delete_item_already_in_trash(call, drive):
    file_ = drive.add_to_trash("gone.txt", b"x")

    with pytest.raises(ToolCallError, match="already in Recently Deleted"):
        await call("delete_drive_item", item_id=file_["drivewsid"])


# --- recover_drive_item -------------------------------------------------------------------

async def test_recover_from_trash(call, drive):
    docs = drive.add_folder("Documents")
    drive.add_file("old.txt", b"x", parent=docs)
    await call("delete_drive_item", path="Documents/old.txt")

    recovered = await call("recover_drive_item", path="old.txt")

    assert recovered["name"] == "old.txt" and recovered["in_trash"] is False
    assert drive.store[TRASH_ID]["items"] == []
    assert "old" in [c["name"] for c in drive.store[ROOT_ID]["items"]]


async def test_recover_into_a_chosen_folder(call, drive):
    drive.add_to_trash("lost.txt", b"x")
    rescued = drive.add_folder("Rescued")

    recovered = await call("recover_drive_item", path="lost.txt", destination="Rescued")

    assert recovered["name"] == "lost.txt"
    assert [c["name"] for c in rescued["items"]] == ["lost"]


async def test_recover_item_not_in_trash(call, drive):
    file_ = drive.add_file("here.txt", b"x")

    with pytest.raises(ToolCallError, match="Recently Deleted"):
        await call("recover_drive_item", item_id=file_["drivewsid"])


# --- refresh_drive ---------------------------------------------------------------------------

async def test_refresh_root_and_trash(call, drive):
    assert await call("refresh_drive") == {"refreshed": "root"}
    assert await call("refresh_drive", trash=True) == {"refreshed": "trash"}
    assert drive.refreshed == ["root", "trash"]
