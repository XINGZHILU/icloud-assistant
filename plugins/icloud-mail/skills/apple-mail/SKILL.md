---
name: apple-mail
description: Use when you need to access the user's iCloud Mail — to read, search or organize their email, download attachments, or draft replies and new messages that only send when the user explicitly asks. Calls the icloud-assistant MCP server, which reads and writes the user's iCloud mail.
---
# Access the user's iCloud mail with the `icloud-assistant` tools

This skill reads and writes the user's iCloud Mail through the mail tools
of the `icloud-assistant` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool
list shows.

| Tool | Use it to |
|---|---|
| `get_mail_folders` | List folder IDs, names, roles (inbox/trash/drafts/sent/junk/archive) and message counts. |
| `get_mail_messages` | List, search or filter messages in one folder; returns summaries with IDs, read/flagged state and previews. |
| `read_mail_message` | Read one message's full body, headers, attachments and thread. |
| `download_mail_attachment` | Save one attachment (including Mail Drop items) to a local path. |
| `create_mail_draft` | Save a new, reply or forward draft — never sends. |
| `edit_mail_draft` | Change recipients, subject, body or add attachments to a draft. |
| `send_mail_draft` | Check then send a draft immediately — the only way mail goes out. |
| `discard_mail_draft` | Move a draft to Trash (recoverable). |
| `update_mail_messages` | Mark read/unread, flag/unflag, move or trash messages in one call. |
| `manage_mail_folder` | Create, rename or permanently delete a custom folder. |

## When to use it

- The user asks about their email: what's unread, whether someone replied,
  or to find a specific message, sender or attachment.
- The user asks you to draft, reply to or forward an email, mark mail read
  or unread, flag messages, file them into folders or trash them.
- The user invokes this skill directly with `$apple-mail`.

## Reading mail

1. **Folder IDs** come from `get_mail_folders` — use the `id`, not the
   name. `get_mail_messages` with no `folder_id` lists the Inbox.
2. **`get_mail_messages`** covers listing (newest first), text search
   (`query`, narrowed by `search_field`) and `unread_only`/`flagged_only`
   filters. It returns summaries: `id`, `folder_id`, `subject`, `sender`,
   `date`, `read`, `flagged`, `has_attachments` and `preview` (a snippet
   only the server supplies, usually on search hits). A null `read` or
   `flagged` means the state couldn't be determined — don't guess it.
3. **`read_mail_message`** with a message `id` (and `folder_id` when known)
   gives the full `text`/`html` body, raw `headers` and the `attachments`
   list; `include_thread` adds the conversation's other messages. Reading
   a message does not mark it read — use `update_mail_messages` for that.
4. **Attachments** download by their `index` from the attachments list
   with `download_mail_attachment`, to a local `path` that must not
   already exist. Mail Drop links expire, so download promptly.

## Drafting and sending mail

- **`create_mail_draft`** only *saves* a draft in the user's Drafts
  folder, which syncs to all their devices. `mode` is "new", "reply" or
  "forward"; replies and forwards need `message_id`. For a reply, leaving
  `to` null replies to the original sender. The `body` is the complete
  text — quoting and forwarded content are not added for you. `attachments`
  takes local file paths. It returns a `draft_id`; keep it.
- **Drafts never send themselves.** Nothing goes out until
  `send_mail_draft`, which re-checks the draft and sends immediately with
  no undo. Always confirm with the user before sending.
- **`edit_mail_draft`** changes fields by `draft_id`; it may return a new
  `draft_id`, so always use the newest one.
- **`discard_mail_draft`** moves a draft to Trash where it stays
  recoverable.
- Only drafts created or edited through these tools can be sent or
  discarded — drafts the user wrote in a mail app can't be handled here.

## Organizing mail

- **`update_mail_messages`** marks read/unread, flags/unflags, moves or
  trashes a list of `message_ids` in one call. `delete: true` moves to
  Trash ('Deleted Messages') — recoverable. There is deliberately no way
  to destroy a message permanently.
- **`manage_mail_folder`** creates, renames or deletes custom folders.
  Deleting is permanent (no Trash step) and removes the folder's messages
  too — always confirm with the user first. System folders can't be
  renamed or deleted.
- A moved message's ID can change: re-list it before further updates.

## If a tool fails or isn't available

- **`Mail folder '…' not found`**: call `get_mail_folders` and retry with
  the exact `id`.
- **`Message '…' not found`**: call `get_mail_messages` in the folder it
  should be in and retry with the exact `id`.
- **"could not confirm the change" / uncertain outcome**: the write may
  already have been applied. Check with `get_mail_messages` or
  `get_mail_folders` before retrying — never retry blindly.
- **`… is not set` or a sign-in/two-factor error**: the mail tools can't
  ask for a password or 2FA code. Pass the message on: the user needs to
  run `icloud-assistant-signin` (or `python -m
  icloud_assistant.icloud` from the plugin folder) in a
  terminal, which saves a trusted session the tools then reuse.
- Never invent mail or claim a mailbox is empty when a call failed.

## Examples

User: anything unread in my inbox?
→ `get_mail_messages` with `unread_only` → summarize subjects, senders
and dates.

User: draft a reply to Sarah's email about Friday
→ `get_mail_messages` with `query` "Friday" → `read_mail_message` on her
message → `create_mail_draft` with `mode` "reply", its `message_id` and
your body → show the user the draft and wait — sending needs a separate
`send_mail_draft` call after they approve.

User: file these receipts and mark them read
→ `get_mail_messages` to find the message IDs → `update_mail_messages`
with `read` true and `move_to_folder` the Receipts folder `id` from
`get_mail_folders`.
