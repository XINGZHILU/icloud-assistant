---
name: icloud-drive
description: Use when you need to access the user's iCloud Drive, to list or find files and folders, read or download a file, upload a local file, rename, move or organize items, or delete and restore them via Recently Deleted. Calls the icloud-drive MCP server, which reads and writes the user's iCloud Drive.
---
# Access the user's iCloud Drive with the `icloud-drive` tools

This skill reads and writes the user's iCloud Drive through the Drive tools of
the `icloud-assistant` MCP server (exposed on the `icloud-drive` server). The
tools' listed names may have a prefix, such as the server or plugin name; use
whichever names your tool list shows.

| Tool | Use it to |
|---|---|
| `list_drive_items` | List the files and folders in a folder, or Recently Deleted. |
| `get_drive_item` | Get one item's details — name, type, size, timestamps, id. |
| `read_drive_file` | Return a text file's content, or download any file to a local path. |
| `upload_drive_file` | Upload a local file into a Drive folder. |
| `rename_drive_item` | Rename a file or folder. |
| `move_drive_items` | Move one or more items into another folder. |
| `create_drive_folder` | Create one folder inside an existing folder. |
| `delete_drive_item` | Move an item to Recently Deleted. |
| `recover_drive_item` | Restore an item from Recently Deleted. |
| `refresh_drive` | Re-fetch the Drive root or trash listing from Apple. |

## When to use it

- The user asks what's in their iCloud Drive, to find or read a file, or to
  download one.
- The user asks you to upload, save, rename, move or organize files or
  folders, or to clean something up.
- The user invokes this skill directly with `$icloud-drive`.

## Paths and ids

Most tools take **either** a `path` like `Documents/reports/file.pdf`
(relative to the Drive root; `root/...` also works, matching is
case-insensitive) **or** an `item_id`/`folder_id` — the `id` field from a
previous result. Paths are friendlier for humans; ids are exact when names
are ambiguous or contain odd characters.

## Browsing and reading

1. **List a folder** with `list_drive_items`: no arguments lists the Drive
   root (the user's top-level folders like `Documents`, plus app folders).
   Pass `path` or `folder_id` to go deeper; pass `in_trash: true` for
   Recently Deleted.
2. **Each entry** has `name`, `type` (`file`, `folder`, ...), `size` in bytes
   (null for folders), timestamps, `id` and `in_trash`.
3. **Read a file** with `read_drive_file`: with no `save_to` it returns the
   file as UTF-8 text (for notes, markdown, code, csv). For binary files
   (PDFs, images, archives) it refuses and asks for `save_to` — pass a local
   path and the file is downloaded there, then read it with normal file
   tools. Folders can't be read.
4. If a file the user just added elsewhere doesn't show up, call
   `refresh_drive` once and list again.

## Uploading and organizing

1. **Upload** with `upload_drive_file`: `local_path` to the folder chosen by
   `folder_path`/`folder_id` (default: Drive root), keeping the local file
   name unless `name` overrides it. iCloud can't overwrite a file in place —
   if the name is taken the call fails; only pass `overwrite: true` when the
   user wants to replace it, which moves the old file to Recently Deleted
   first so the replace is recoverable.
2. **Rename** with `rename_drive_item` (`new_name` keeps or changes the
   extension), **move** with `move_drive_items` (`paths` plus a `destination`
   folder), **create folders** with `create_drive_folder` — one folder at a
   time; the parent path must already exist.
3. These all write to the user's real Drive, which syncs to all their
   devices. Confirm the details with the user first if anything is unclear,
   and never retry a write that already succeeded.

## Deleting and restoring

1. **Confirm with the user which item to delete.** `delete_drive_item` only
   moves the item to Recently Deleted — there is no permanent-delete tool.
   The item stays recoverable there for a limited time (about 30 days); the
   user empties Recently Deleted in iCloud itself.
2. **Restore** with `recover_drive_item`, using the item's name as it
   appears in Recently Deleted (`list_drive_items` with `in_trash: true`)
   or its `id`. It returns to its original folder unless you pass a
   `destination` folder.

## If a tool fails or isn't available

- **`No item named '…'`**: call `list_drive_items` on the parent folder and
  retry with the exact name, or use the item's `id`.
- **`No iCloud Drive item with id '…'`**: the id is stale or wrong — list the
  folder again for current `id` values.
- **`'…' already contains '…'`** on upload: pass `overwrite: true` only if
  the user asked to replace the file; the old version goes to Recently
  Deleted.
- **Binary or large file from `read_drive_file`**: call it again with
  `save_to` set to a local path.
- **`does not appear to be in Recently Deleted`**: the item isn't in the
  trash — list Recently Deleted first to get the right item.
- **A sign-in or two-factor error**: the Drive tools can't ask for a
  password or 2FA code themselves. Pass the message on: the user needs to
  run `icloud-assistant-signin` (or `python -m
  icloud_assistant.icloud` from the plugin folder) in a
  terminal, which saves a trusted session the tools then reuse.
- **Anything else**, or the tools aren't in your tool list: tell the user
  that the `icloud-assistant` MCP server isn't working, and include the
  error message. Suggest they check that the server or plugin is enabled in
  their agent app and that the app's logs show it connecting.
- Never invent file contents or say a file doesn't exist when a call failed.

## Examples

User: what's in my Documents folder?
→ `list_drive_items` with `path: "Documents"` → summarize the entries.

User: read my todo.txt in iCloud Drive
→ `read_drive_file` with `path: "todo.txt"` → answer from the `text` field.

User: download my lease PDF
→ `read_drive_file` with `path` and `save_to: "~/Downloads/lease.pdf"` →
confirm where it was saved.

User: save this report to my iCloud Drive Documents folder
→ `upload_drive_file` with `local_path` and `folder_path: "Documents"` →
confirm the upload. If it says the name exists, ask before retrying with
`overwrite: true`.

User: tidy my Downloads folder in Drive — move the PDFs into Documents
→ `list_drive_items` on the source folder → `move_drive_items` with the
matching paths and `destination: "Documents"` → confirm the move.

User: delete the old draft from my Drive
→ `list_drive_items`/`get_drive_item` to find it, confirm it's the right
one with the user → `delete_drive_item` → tell the user it's in Recently
Deleted, where they can restore it.
