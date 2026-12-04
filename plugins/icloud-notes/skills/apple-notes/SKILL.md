---
name: apple-notes
description: Use when you need to access the user's Apple Notes, to read a note's content, list the notes in a folder, create or edit a note, pin it, tag it, tick a checklist item, export it to HTML, download an attachment, move it, delete it, or manage the folders themselves. Calls the icloud-assistant MCP server, which reads and writes the user's iCloud notes.
---
# Access the user's notes with the `icloud-assistant` tools

This skill reads and writes the user's Apple Notes through the note tools of
the `icloud-assistant` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool
list shows.

| Tool | Use it to |
|---|---|
| `get_note_folders` | List the user's Notes folders and their IDs. |
| `create_note_folder` | Create a folder, optionally inside another folder. |
| `update_note_folder` | Rename a folder and/or move it into another folder in one call. |
| `delete_note_folder` | Permanently delete an *empty* folder. |
| `get_notes` | List note titles and snippets, in one folder or across all folders. |
| `read_note` | Read a note's full text and attachment list by its ID. |
| `add_note` | Create a note in one folder. |
| `edit_note` | Replace a note's title/text, pin it, or add/remove hashtags — in one call. |
| `set_checklist_item` | Tick or untick one checklist line without rewriting the note. |
| `export_note` | Render a note to HTML, returned or saved to a folder. |
| `download_note_attachment` | Save a note's image/file/scan attachment to disk. |
| `move_note` | Move a note to another folder, or restore it from Recently Deleted. |
| `delete_note` | Move a note to Recently Deleted by its ID. |

## When to use it

- The user asks what's in their notes, to find or read a note, or what they
  wrote down about something.
- The user asks you to write, draft or save a note, or to change, pin, tag or
  add to an existing note — or to tick something off a checklist note.
- The user asks to export or back up a note, or to save a file, photo or scan
  that's attached to a note.
- The user asks to organise their notes: new folders, renaming or nesting
  folders, moving notes around, cleaning up.
- The user invokes this skill directly with `$apple-notes`.

## Reading notes

1. **List notes** with `get_notes`. With no `folder_id` it returns the most
   recently modified notes across all folders; pass a folder `id` from
   `get_note_folders` to list just that folder. `limit` defaults to 50.
2. **Each entry** has `id`, `title`, `snippet` (the first lines of the
   note), `modified`, and its `folder_id`/`folder_name`. That's enough to
   answer "do I have a note about X" without reading each one.
3. **Read the full text** with `read_note` and the note's `id`. The `text`
   field holds the whole note as plain text; `attachments` lists any images,
   files or scans with the `id` values `download_note_attachment` needs.
4. **Locked notes** show up with `is_locked` and a title, but `read_note`
   can't open them — tell the user to unlock the note in the Notes app.
   Notes in Recently Deleted have `is_deleted`; they still read but can't
   be edited.

## Creating a note

1. **Choose the folder** from `get_note_folders` — the one the user named,
   or the obvious default (usually "Notes"), or ask in one short question.
   Pass its `id` as `folder_id`. A folder with `is_trash` can't hold new
   notes.
2. **Call `add_note` once** with `title` and `text`. `title` becomes the
   note's first line, styled as its heading in Apple Notes; `text` is the
   rest of the body.
3. Notes are **plain text only** — line breaks are kept, but markdown and
   other formatting are not rendered. Checklists, tables and attachments can
   only be added in the Notes app; hashtags and pinning can be set after
   creation with `edit_note`.
4. `add_note` writes to the user's real notes, which sync to all their
   devices. Never create a note the user didn't ask for, and don't call it
   again to "retry" after a success.

## Editing, pinning and tagging a note

1. **`read_note` first** to get the current content — `edit_note` replaces
   the whole body when you pass `text`, it can't append. Build the new full
   text yourself (for example, the old text plus an appended section).
2. **Call `edit_note` once** with the note's `id`. `title`, `text`,
   `pinned`, `add_tags` and `remove_tags` are independent: null keeps the
   current value, so you can pin or tag a note without touching its text.
   Tags work with or without the leading `#`.
3. **Limits.** Passing `text` flattens the note to plain text — formatting,
   checklists and tables are lost, and notes with attachments can't be
   edited at all (the tool refuses). Pin and tag changes don't flatten
   anything. Locked and deleted notes can't be edited.
4. If a pin or tag step fails after the text was saved, the error says what
   was already changed — read the message before retrying.

## Ticking a checklist item

1. **`read_note` the note** and count its checklist lines from the top,
   starting at 1 — the title isn't a checklist item.
2. **Call `set_checklist_item`** with the note's `id`, that `item` number,
   and `checked` true or false. It changes only that line's tick, keeping
   the checklist formatting `edit_note` would destroy.

## Exporting a note and saving attachments

1. **`export_note` with no `path`** returns the note as an HTML fragment —
   good for showing the user rendered content without writing files.
2. **`export_note` with a `path`** (a directory) writes a full HTML page and
   downloads the note's attachments next to it; it returns the file path.
3. **`download_note_attachment`** saves one attachment: get its `id` from
   `read_note`'s `attachments` list, pass a directory `path`, and it returns
   the saved file's path.

## Managing folders

1. **`create_note_folder`** makes a folder; pass `parent_folder_id` to nest
   it inside another folder from `get_note_folders`.
2. **`update_note_folder`** renames (`name`) and/or moves
   (`parent_folder_id`) a folder in one call — notes inside are untouched.
3. **`delete_note_folder`** permanently deletes an *empty* folder. It cannot
   delete a folder that still holds notes or subfolders (their notes are
   never deleted by this) — empty it first with `move_note`/`delete_note`.
   Unlike notes, a deleted folder does NOT go to Recently Deleted: it cannot
   be undone, so always confirm with the user first. The Recently Deleted
   folder itself can never be deleted.

## Moving a note

1. **Find the note's ID** with `get_notes`, and the destination folder's
   `id` with `get_note_folders`.
2. **Call `move_note` once** with both IDs. Passing a note that's in
   Recently Deleted restores it into the folder instead. You can't move a
   note *to* Recently Deleted — use `delete_note`.

## Deleting a note

1. **Confirm with the user which note to delete.** Deleting is a soft
   delete: the note moves to Recently Deleted, where the user can restore
   it for a limited time (about 30 days).
2. **Call `delete_note` once** with the note's `id`. It can't permanently
   delete a note — for that, the user empties Recently Deleted in the
   Notes app.

## If a tool fails or isn't available

- **`Folder '…' not found`**: call `get_note_folders` and retry with the
  exact `id` value. If nothing matches, show the user the available
  folders.
- **`Note '…' not found`**: call `get_notes` and retry with the exact `id`.
- **`This note cannot be edited`**: the note has attachments or other
  content only the Notes app can change — tell the user to edit it there.
- **`The note changed since it was read`**: call `read_note` again and
  retry the edit, move or delete.
- **`The folder changed since it was listed`**: call `get_note_folders`
  again and retry.
- **`This note cannot be moved` / `cannot be deleted`**: the note is
  shared, locked or has content only the Notes app can change — tell the
  user to do it there.
- **`Changes already saved: …`**: a multi-part `edit_note` partly
  succeeded. Tell the user which changes went through; only retry the rest.
- **A sign-in or two-factor error**: the note tools can't ask for a
  password or 2FA code themselves. Pass the message on: the user needs to
  run `icloud-assistant-signin` (or `python -m
  icloud_assistant.icloud` from the plugin folder) in a
  terminal, which saves a trusted session the tools then reuse. Notes and
  Reminders share the same session.
- **Anything else**, or the tools aren't in your tool list: tell the user
  that the `icloud-assistant` MCP server isn't working, and include the
  error message. Suggest they check that the server or plugin is enabled in
  their agent app and that the app's logs show `icloud-assistant`
  connecting.
- Never invent note contents or say a note doesn't exist when a call
  failed.

## Examples

User: what did I write down about the bathroom renovation?
→ `get_notes` → `read_note` on the matching `id` → answer from the note's
text.

User: save a note with the wifi password
→ `get_note_folders` for the obvious folder's `id` → `add_note` with a
title and the details as `text` → confirm what was created.

User: add "check the gutters" to my house tasks note
→ `get_notes` to find it → `read_note` → `edit_note` with the note's `id`
and `text` = current text plus the new line → confirm the edit.

User: pin my travel checklist and tag it #trips
→ `get_notes` to find it → `edit_note` with the note's `id`,
`pinned=true` and `add_tags=["trips"]` → confirm the change.

User: tick "buy milk" off my shopping list
→ `get_notes` → `read_note` to count the checklist lines →
`set_checklist_item` with the `id`, `item` number and `checked=true`.

User: save the boarding pass attached to my Japan note
→ `get_notes` → `read_note` for the attachment `id` →
`download_note_attachment` with the `id` and a download folder.

User: make a "Receipts" folder inside Finance
→ `get_note_folders` for Finance's `id` → `create_note_folder` with
`name` and `parent_folder_id` → confirm it was created.

User: move my shopping note to the Personal folder
→ `get_notes` to find the note's `id` → `get_note_folders` for the
Personal folder's `id` → `move_note` with both → confirm the move.

User: delete the old wifi password note
→ `get_notes` to find it, confirm it's the right one with the user →
`delete_note` with its `id` → tell the user it's in Recently Deleted.
