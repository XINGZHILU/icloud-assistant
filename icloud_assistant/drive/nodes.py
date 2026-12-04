"""Conversion and lookup helpers for the iCloud Drive tools.

pyicloud's ``DriveService`` exposes a tree of ``DriveNode`` objects: children
are reached by name (``folder["Sub folder"]``) and any item can be fetched
directly by its ``drivewsid`` through ``drive.get_node_data``. The tools accept
either form — a slash path like ``Documents/reports/file.pdf`` or an ``id``
from a previous tool result — and this module resolves both to a node.
"""
from typing import TypedDict

from pyicloud.exceptions import PyiCloudAPIResponseException
from pyicloud.services.drive import DriveNode

from icloud_assistant.app import ToolError


class NodeDict(TypedDict):
    """An iCloud Drive item, as the Drive tools return it."""

    id: str | None
    name: str
    type: str
    size: int | None
    date_modified: str | None
    date_changed: str | None
    date_last_open: str | None
    owner_record_name: str | None
    in_trash: bool


def _iso(dt) -> str | None:
    return dt.isoformat() if dt is not None else None


def node_to_dict(node: DriveNode) -> NodeDict:
    """Convert a pyicloud ``DriveNode`` into a tool-friendly dict."""
    return {
        "id": node.data.get("drivewsid"),
        "name": node.name,
        "type": node.type,
        "size": node.size,
        "date_modified": _iso(node.date_modified),
        "date_changed": _iso(node.date_changed),
        "date_last_open": _iso(node.date_last_open),
        "owner_record_name": node.owner_record_name,
        "in_trash": _in_trash(node),
    }


def _in_trash(node: DriveNode) -> bool:
    """Items in Recently Deleted carry a 'restorePath' back to their old folder;
    the trash root itself reports type 'trash'."""
    return node.type == "trash" or bool(node.data.get("restorePath"))


def get_node(
        drive,
        path: str | None = None,
        item_id: str | None = None,
        in_trash: bool = False,
) -> DriveNode:
    """Resolve a Drive item from a slash path or an id (drivewsid).

    ``drive`` is a pyicloud ``DriveService``. Paths are walked from the Drive
    root, or from the trash root when ``in_trash`` is set; a leading 'root'
    segment is ignored. Matching is case-insensitive, like iCloud Drive itself.
    """
    if item_id:
        return node_by_id(drive, item_id)
    base = drive.trash if in_trash else drive.root
    parts = [part for part in (path or "").split("/") if part]
    if parts and not in_trash and parts[0].lower() == "root":
        parts = parts[1:]
    node = base
    for part in parts:
        node = _child(node, part, path or "")
    return node


def _child(node: DriveNode, name: str, full_path: str) -> DriveNode:
    try:
        children = node.get_children()
    except (KeyError, NotADirectoryError, PyiCloudAPIResponseException):
        raise ToolError(
            f"'{full_path}' cannot be resolved: '{node.name}' is not a folder "
            "with a readable list of items."
        )
    for child in children:
        if child.name == name or child.name.lower() == name.lower():
            return child
    raise ToolError(
        f"No item named '{name}' inside '{node.name}' (while resolving "
        f"'{full_path}'). Call list_drive_items to see what's there."
    )


def node_by_id(drive, item_id: str) -> DriveNode:
    """Fetch a Drive item by its drivewsid, as returned in a result's 'id'."""
    try:
        return DriveNode(drive, drive.get_node_data(item_id))
    except (PyiCloudAPIResponseException, KeyError, IndexError) as error:
        raise ToolError(
            f"No iCloud Drive item with id '{item_id}' ({error}). "
            "Call list_drive_items for the available item ids."
        )


def resolve(drive, path_or_id: str, in_trash: bool = False) -> DriveNode:
    """Resolve a value that may be either a slash path or an id (drivewsid).

    Drive ids always contain '::' (for example
    'FOLDER::com.apple.CloudDocs::abc123'); file paths do not.
    """
    if path_or_id and "::" in path_or_id:
        return node_by_id(drive, path_or_id)
    return get_node(drive, path=path_or_id, in_trash=in_trash)


def folder_or_fail(node: DriveNode) -> DriveNode:
    """Return the node if it can hold children, else fail."""
    if node.type == "file":
        raise ToolError(f"'{node.name}' is a file, not a folder.")
    return node


def find_child(node: DriveNode, name: str) -> DriveNode | None:
    """The child of a folder with this name, case-insensitively, or None."""
    try:
        children = node.get_children()
    except (KeyError, NotADirectoryError, PyiCloudAPIResponseException):
        return None
    for child in children:
        if child.name == name or child.name.lower() == name.lower():
            return child
    return None
