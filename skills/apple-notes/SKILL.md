---
name: apple-notes
description: Use when you need to access the user's Apple Notes, to read a note's content, list the notes in a folder, create or edit a note, move it to another folder, or delete it. Calls the icloud-assistant MCP server, which reads and writes the user's iCloud notes.
---
# Access the user's notes with the `icloud-assistant` tools

This skill reads and writes the user's Apple Notes through the note tools of
the `icloud-assistant` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool
list shows.

| Tool | Use it to |
|---|---|
| `get_note_folders` | List the user's Notes folders and their IDs. |
| `get_notes` | List note titles and snippets, in one folder or across all folders. |
| `read_note` | Read a note's full text by its ID. |
| `add_note` | Create a note in one folder. |
| `edit_note` | Replace a note's title and/or body text by its ID. |
| `move_note` | Move a note to another folder, or restore it from Recently Deleted. |
| `delete_note` | Move a note to Recently Deleted by its ID. |

## When to use it

- The user asks what's in their notes, to find or read a note, or what they
  wrote down about something.
- The user asks you to write, draft or save a note, or to change or add to
  an existing note.
- The user invokes this skill directly with `$apple-notes`.

## Reading notes

1. **List notes** with `get_notes`. With no `folder_id` it returns the most
   recently modified notes across all folders; pass a folder `id` from
   `get_note_folders` to list just that folder. `limit` defaults to 50.
2. **Each entry** has `id`, `title`, `snippet` (the first lines of the
   note), `modified`, and its `folder_id`/`folder_name`. That's enough to
   answer "do I have a note about X" without reading each one.
3. **Read the full text** with `read_note` and the note's `id`. The `text`
   field holds the whole note as plain text.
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
   other formatting are not rendered. No attachments, checklists, tables or
   tags can be created. If the user needs one of these, tell them it isn't
   supported and they can add it in the Notes app.
4. `add_note` writes to the user's real notes, which sync to all their
   devices. Never create a note the user didn't ask for, and don't call it
   again to "retry" after a success.

## Editing a note

1. **`read_note` first** to get the current content — `edit_note` replaces
   the whole body, it can't append. Build the new full text yourself (for
   example, the old text plus an appended section).
2. **Call `edit_note` once** with the note's `id`. `title` and `text` are
   independent: null keeps the current value. Pass at least one.
3. **Limits.** Editing flattens the note to plain text — formatting,
   checklists and tables are lost, and notes with attachments can't be
   edited at all (the tool refuses). Warn the user before editing a note
   that contains anything but plain text. Locked and deleted notes can't
   be edited either.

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
- **`This note cannot be moved` / `cannot be deleted`**: the note is
  shared, locked or has content only the Notes app can change — tell the
  user to do it there.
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

User: move my shopping note to the Personal folder
→ `get_notes` to find the note's `id` → `get_note_folders` for the
Personal folder's `id` → `move_note` with both → confirm the move.

User: delete the old wifi password note
→ `get_notes` to find it, confirm it's the right one with the user →
`delete_note` with its `id` → tell the user it's in Recently Deleted.
