"""iCloud Drive tools: browse, read, upload, organize and trash files, through pyicloud."""
import io
import os
from pathlib import Path
from typing import Annotated

from pydantic import Field
from pyicloud.exceptions import PyiCloudAPIResponseException
from pyicloud.services.drive import DriveNode

from icloud_assistant.app import ToolError
from icloud_assistant.drive.nodes import (
    NodeDict,
    find_child,
    folder_or_fail,
    get_node,
    node_by_id,
    node_to_dict,
    resolve,
)
from icloud_assistant.icloud import login

# Text results larger than this are almost certainly better handled as a file.
MAX_INLINE_BYTES = 1_000_000

PathArg = Annotated[str | None, Field(
    description=(
        "Path of the item inside iCloud Drive, such as 'Documents/reports/file.pdf', "
        "relative to the Drive root (a leading 'root/' is accepted too). "
        "Matching is case-insensitive. Pass null to use the item's id instead."
    ),
)]
ItemId = Annotated[str | None, Field(
    description=(
        "The item's id (drivewsid), exactly as the 'id' field of list_drive_items "
        "or get_drive_item returns it. Pass null to use path instead."
    ),
)]
FolderPath = Annotated[str | None, Field(
    description=(
        "Path of the target folder, such as 'Documents' or 'Documents/reports', "
        "relative to the Drive root. Pass null for the Drive root itself, or to "
        "use folder_id instead."
    ),
)]
FolderId = Annotated[str | None, Field(
    description=(
        "The folder's id (drivewsid), as returned in the 'id' field by "
        "list_drive_items or get_drive_item. Pass null to use folder_path instead."
    ),
)]


def _api_error(what: str, error: Exception) -> ToolError:
    return ToolError(f"Could not {what}: {error}")


def _file_or_fail(node: DriveNode) -> DriveNode:
    if node.type != "file":
        raise ToolError(
            f"'{node.name}' is a {node.type}, not a file. "
            "Only files can be read or downloaded."
        )
    return node


def _refetch(drive, node: DriveNode) -> NodeDict:
    """Fresh details for a node after a write (etags change); falls back to the
    node's last-known data when the refetch fails."""
    try:
        return node_to_dict(node_by_id(drive, node.data["drivewsid"]))
    except (ToolError, KeyError):
        return node_to_dict(node)


def _created_dict(folder: DriveNode, name: str, type: str) -> NodeDict:
    """A just-created child's details, or a minimal dict when the folder's
    child list can't be refreshed."""
    child = find_child(folder, name) or find_child_force(folder, name)
    if child is not None:
        return node_to_dict(child)
    return {
        "id": None,
        "name": name,
        "type": type,
        "size": None,
        "date_modified": None,
        "date_changed": None,
        "date_last_open": None,
        "owner_record_name": None,
        "in_trash": False,
    }


def find_child_force(folder: DriveNode, name: str) -> DriveNode | None:
    try:
        children = folder.get_children(force=True)
    except (KeyError, NotADirectoryError, PyiCloudAPIResponseException):
        return None
    for child in children:
        if child.name == name or child.name.lower() == name.lower():
            return child
    return None


def list_drive_items(
        path: PathArg = None,
        folder_id: FolderId = None,
        in_trash: Annotated[bool, Field(
            description=(
                "List Recently Deleted instead of a normal folder: with no path "
                "or folder_id it lists the trash itself; a path is resolved "
                "inside the trash."
            ),
        )] = False,
) -> list[NodeDict]:
    """List the files and folders inside one iCloud Drive folder.

    With no arguments this lists the Drive root, which contains the user's
    top-level folders such as 'Documents' and the app folders. Pass a folder
    'path' (like 'Documents/reports') or a 'folder_id' from a previous result
    to list inside it; pass in_trash=true to list Recently Deleted instead.
    Each result's 'id' is the value other Drive tools take as item_id or
    folder_id. An empty list means the folder is empty.
    """
    drive = login().drive
    folder = folder_or_fail(get_node(drive, path=path, item_id=folder_id, in_trash=in_trash))
    try:
        children = folder.get_children()
    except (KeyError, PyiCloudAPIResponseException) as error:
        raise _api_error(f"list the items in '{folder.name}'", error)
    return [node_to_dict(child) for child in children]


def get_drive_item(
        path: PathArg = None,
        item_id: ItemId = None,
        in_trash: Annotated[bool, Field(
            description="Resolve the path inside Recently Deleted instead of the Drive root.",
        )] = False,
) -> NodeDict:
    """Get one iCloud Drive item's details: name, type, size and timestamps.

    Pass either 'path' (like 'Documents/reports/file.pdf') or 'item_id' from a
    previous result's 'id' field. 'type' is 'file', 'folder', 'app_library' or
    'trash'; 'size' is in bytes (null for folders); 'in_trash' tells whether
    the item is sitting in Recently Deleted.
    """
    drive = login().drive
    return node_to_dict(get_node(drive, path=path, item_id=item_id, in_trash=in_trash))


def read_drive_file(
        path: PathArg = None,
        item_id: ItemId = None,
        save_to: Annotated[str | None, Field(
            description=(
                "Local path to download the file to, such as '/tmp/report.pdf'. "
                "Pass null to return the file's content as text instead — only "
                "use that for plain-text files."
            ),
        )] = None,
) -> dict:
    """Read an iCloud Drive file's content, inline or by downloading it.

    Without 'save_to', the file is downloaded and returned as UTF-8 text in the
    'text' field — good for notes, markdown, code, csv and similar. If the file
    is not decodable text (a PDF, image, archive...) the call fails and asks
    for 'save_to': pass a local path and the file is written there instead,
    then read it with normal file tools. Fails on folders and packages.
    """
    drive = login().drive
    node = _file_or_fail(get_node(drive, path=path, item_id=item_id))
    try:
        content = node.open().content
    except (PyiCloudAPIResponseException, KeyError) as error:
        raise _api_error(f"download '{node.name}'", error)
    if save_to:
        target = Path(save_to).expanduser()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        except OSError as error:
            raise _api_error(f"save the file to '{target}'", error)
        return {
            "name": node.name,
            "saved_to": str(target),
            "size": len(content),
        }
    if len(content) > MAX_INLINE_BYTES:
        raise ToolError(
            f"'{node.name}' is {len(content)} bytes, too large to return as text. "
            "Call read_drive_file again with save_to set to a local path to "
            "download it instead."
        )
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError(
            f"'{node.name}' is not a text file. Call read_drive_file again with "
            "save_to set to a local path to download it, then read it with "
            "normal file tools."
        )
    return {"name": node.name, "size": len(content), "text": text}


def upload_drive_file(
        local_path: Annotated[str, Field(
            description="Path of the file on this computer to upload, such as '/tmp/report.pdf'.",
        )],
        folder_path: FolderPath = None,
        folder_id: FolderId = None,
        name: Annotated[str | None, Field(
            description="File name to store in iCloud Drive. Pass null to keep the local file's name.",
        )] = None,
        overwrite: Annotated[bool, Field(
            description=(
                "What to do when the folder already contains an item with this "
                "name. False (default) fails instead of overwriting. True moves "
                "the existing item to Recently Deleted first — the old version "
                "can be restored from there — then uploads the new file."
            ),
        )] = False,
) -> NodeDict:
    """Upload a local file into an iCloud Drive folder and return its details.

    This writes to the user's real iCloud Drive, so confirm the destination
    with the user first if anything is unclear. The folder is chosen by
    'folder_path' (like 'Documents/reports') or 'folder_id'; with neither, the
    file goes to the Drive root. iCloud cannot overwrite a file in place: when
    the name is already taken this fails unless 'overwrite' is true, in which
    case the existing item is moved to Recently Deleted first — the only
    "rewrite" path — so an accidental replace is recoverable from there.
    """
    drive = login().drive
    source = Path(local_path).expanduser()
    if not source.is_file():
        raise ToolError(f"No local file at '{local_path}'.")
    folder = folder_or_fail(get_node(drive, path=folder_path, item_id=folder_id))
    upload_name = name or source.name
    existing = find_child(folder, upload_name)
    if existing is not None:
        if not overwrite:
            raise ToolError(
                f"'{folder.name}' already contains '{upload_name}'. Nothing was "
                "uploaded. Pass overwrite=true to replace it: the existing item "
                "is moved to Recently Deleted first, where it can be restored."
            )
        try:
            existing.move_to_trash()
        except PyiCloudAPIResponseException as error:
            raise _api_error(
                f"move the existing '{upload_name}' to Recently Deleted", error)
    try:
        payload = io.BytesIO(source.read_bytes())
        payload.name = upload_name  # pyicloud takes the file name from .name
        folder.upload(payload)
    except (PyiCloudAPIResponseException, OSError) as error:
        raise _api_error(f"upload '{source}'", error)
    return _created_dict(folder, upload_name, "file")


def rename_drive_item(
        path: PathArg = None,
        item_id: ItemId = None,
        new_name: Annotated[str, Field(
            description=(
                "The item's new name, including its extension for files, such as "
                "'report-final.pdf'."
            ),
        )] = "",
) -> NodeDict:
    """Rename one iCloud Drive file or folder and return its details.

    The item is chosen by 'path' (like 'Documents/draft.txt') or 'item_id'.
    Renaming a file can also change its extension. This writes to the user's
    real Drive, so confirm with the user first if anything is unclear.
    """
    if not new_name:
        raise ToolError("Pass the item's new name in 'new_name'.")
    drive = login().drive
    node = get_node(drive, path=path, item_id=item_id)
    try:
        node.rename(new_name)
    except PyiCloudAPIResponseException as error:
        raise _api_error(f"rename '{node.name}'", error)
    return _refetch(drive, node)


def move_drive_items(
        paths: Annotated[list[str], Field(
            description=(
                "The items to move, each as a path like 'Documents/draft.txt' "
                "or an id (drivewsid) from a previous result."
            ),
            min_length=1,
        )],
        destination: Annotated[str, Field(
            description=(
                "The folder to move them into: a folder path like "
                "'Documents/archive' or a folder id (drivewsid) from a previous "
                "result."
            ),
        )],
) -> list[NodeDict]:
    """Move one or more iCloud Drive items into another folder.

    Every item in 'paths' is moved into 'destination' in one call. This writes
    to the user's real Drive, so confirm with the user first if anything is
    unclear. To put something in Recently Deleted use delete_drive_item; to
    bring something out of it use recover_drive_item. Returns the moved
    items' details.
    """
    drive = login().drive
    target = folder_or_fail(resolve(drive, destination))
    if target.type == "trash":
        raise ToolError(
            "Items cannot be moved into Recently Deleted this way. "
            "Use delete_drive_item instead."
        )
    nodes = [resolve(drive, path) for path in paths]
    try:
        drive.move_nodes_to_node(nodes, target)
    except PyiCloudAPIResponseException as error:
        raise _api_error(f"move the items into '{target.name}'", error)
    return [_refetch(drive, node) for node in nodes]


def create_drive_folder(
        path: Annotated[str, Field(
            description=(
                "Full path of the new folder, such as 'Documents/new project'. "
                "Everything before the last '/' must already exist: this creates "
                "one folder, not a whole tree."
            ),
        )],
) -> NodeDict:
    """Create one folder inside iCloud Drive and return its details.

    'Documents/new project' creates 'new project' inside the existing
    'Documents' folder; a bare name like 'new project' creates it in the Drive
    root. This writes to the user's real Drive, so confirm with the user first
    if anything is unclear. Fails if the parent path doesn't exist or a sibling
    already has that name.
    """
    drive = login().drive
    parts = [part for part in path.split("/") if part]
    if parts and parts[0].lower() == "root":
        parts = parts[1:]
    if not parts:
        raise ToolError(
            "Pass the new folder's full path, such as 'Documents/new project'."
        )
    *parent_parts, folder_name = parts
    parent = get_node(drive, path="/".join(parent_parts))
    folder_or_fail(parent)
    if parent.type == "trash":
        raise ToolError("New folders cannot be created inside Recently Deleted.")
    if find_child(parent, folder_name) is not None:
        raise ToolError(
            f"'{parent.name}' already contains an item named '{folder_name}'."
        )
    try:
        parent.mkdir(folder_name)
    except PyiCloudAPIResponseException as error:
        raise _api_error(f"create the folder '{folder_name}'", error)
    return _created_dict(parent, folder_name, "folder")


def delete_drive_item(
        path: PathArg = None,
        item_id: ItemId = None,
) -> NodeDict:
    """Move one iCloud Drive item to Recently Deleted.

    This is a soft delete only: the item stays in Recently Deleted (iCloud's
    trash), where the user can restore it for a limited time — there is no
    permanent-delete tool. Always confirm with the user which item to delete
    before calling this. Pass the item's 'path' (like 'Documents/draft.txt')
    or 'item_id'. Use recover_drive_item to undo a delete.
    """
    drive = login().drive
    node = get_node(drive, path=path, item_id=item_id)
    if node.data.get("restorePath"):
        raise ToolError(f"'{node.name}' is already in Recently Deleted.")
    try:
        node.move_to_trash()
    except PyiCloudAPIResponseException as error:
        raise _api_error(f"move '{node.name}' to Recently Deleted", error)
    return _refetch(drive, node)


def recover_drive_item(
        path: PathArg = None,
        item_id: ItemId = None,
        destination: Annotated[str | None, Field(
            description=(
                "Optional folder to put the recovered item in, as a folder path "
                "or id. Pass null to restore it to where it was deleted from."
            ),
        )] = None,
) -> NodeDict:
    """Restore one item from Recently Deleted back into iCloud Drive.

    The item is chosen by 'path' as it appears inside Recently Deleted (list it
    first with list_drive_items and in_trash=true) or by 'item_id'. With no
    'destination', iCloud puts the item back in the folder it was deleted from;
    pass 'destination' to file it somewhere else instead. Returns the restored
    item's details.
    """
    drive = login().drive
    node = get_node(drive, path=path, item_id=item_id, in_trash=True)
    try:
        node.recover()
    except ValueError as error:
        raise ToolError(
            f"'{node.name}' does not appear to be in Recently Deleted ({error})."
        )
    except PyiCloudAPIResponseException as error:
        raise _api_error(f"recover '{node.name}'", error)
    if destination:
        target = folder_or_fail(resolve(drive, destination))
        try:
            drive.move_nodes_to_node([node_by_id(drive, node.data["drivewsid"])], target)
        except PyiCloudAPIResponseException as error:
            raise _api_error(
                f"move the recovered '{node.name}' into '{target.name}'", error)
    return _refetch(drive, node)


def refresh_drive(
        trash: Annotated[bool, Field(
            description=(
                "False (default) re-fetches the Drive root's listing; true "
                "re-fetches Recently Deleted instead. Call the matching "
                "list_drive_items afterwards to see the fresh items."
            ),
        )] = False,
) -> dict:
    """Re-fetch iCloud Drive's folder data from Apple.

    Drive data is cached by the session, so a file the user just added or
    removed on another device may not show up yet. This refreshes the root
    listing — or Recently Deleted when trash=true — so later calls see the
    current state.
    """
    drive = login().drive
    try:
        if trash:
            drive.refresh_trash()
        else:
            drive.refresh_root()
    except PyiCloudAPIResponseException as error:
        raise _api_error("refresh iCloud Drive", error)
    return {"refreshed": "trash" if trash else "root"}


TOOLS = (
    list_drive_items,
    get_drive_item,
    read_drive_file,
    upload_drive_file,
    rename_drive_item,
    move_drive_items,
    create_drive_folder,
    delete_drive_item,
    recover_drive_item,
    refresh_drive,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
