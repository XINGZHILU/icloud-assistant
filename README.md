# iCloud Assistant

Your iCloud, for AI agents: eleven MCP servers — one per iCloud service — plus skills that tell the agent how to use them. It works with nanobot, Claude Code, Codex, OpenClaw, Hermes Agent, DeepSeek Harness, Claude Desktop, Cursor, VS Code and other MCP clients, on macOS, Windows and Linux.

The repo is a **plugin marketplace**: it offers eleven plugins — `icloud-calendar`, `icloud-reminders`, `icloud-mail`, `icloud-invites`, `icloud-contacts`, `icloud-notes`, `icloud-drive`, `icloud-photos`, `icloud-devices`, `icloud-hidemyemail` and `icloud-account`. Install all of them, or just the ones you want — they share one sign-in. There's also an all-in-one server (`icloud-assistant`) that exposes every tool at once.

Nothing the tools can do is unrecoverable: deletes go to Recently Deleted or Trash (photos, notes, reminders, drive files, mail), drafts must be sent explicitly, and there is no way to erase a device, permanently delete mail or files, or delete a Hide My Email address.

## The eleven plugins

### icloud-calendar

| Tool | What it does |
|---|---|
| `get_calendars` | Lists the IDs and names of your iCloud calendars. |
| `add_calendar` | Creates a new iCloud calendar. |
| `remove_calendar` | Removes a calendar and all its events. |
| `get_events` | Reads events from one iCloud calendar between two times. Repeating events are expanded into individual occurrences. |
| `add_event` | Creates an event (title, start, end, location, notes, alerts, invitees, repetition) in one iCloud calendar. |
| `edit_event` | Changes an existing event's details — including its alerts and invitees — by calendar ID and event ID. |
| `delete_event` | Deletes an event from one iCloud calendar, by calendar ID and event ID. |

### icloud-reminders

| Tool | What it does |
|---|---|
| `get_reminder_lists` | Lists the IDs, names and reminder counts of your Apple Reminders lists. |
| `get_reminders` | Reads the reminders in one list — including their tags, alerts, attachments and repeat rules — optionally including completed ones. |
| `add_reminder` | Creates a reminder (title, notes, due date, priority, flag, subtask, tags, early/urgent/location alerts) in one list. |
| `update_reminder` | Changes or completes an existing reminder — title, notes, due date, priority, flag, and adding/removing tags and alerts — in one call. |
| `set_reminder_recurrence` | Sets, changes or removes a reminder's repeat rule (frequency, interval, count). |
| `add_reminder_attachment` / `remove_reminder_attachment` | Adds or removes a URL attachment on a reminder. |
| `delete_reminder` | Deletes a reminder and its subtasks (a soft delete: it stays in Recently Deleted). |

### icloud-mail

| Tool | What it does |
|---|---|
| `get_mail_folders` | Lists the mail folders and their IDs. |
| `get_mail_messages` | Lists, searches and filters messages in one call (folder, query, unread/flagged, sender, limit). |
| `read_mail_message` | Reads one message's headers, body and attachment list, optionally with its thread. |
| `download_mail_attachment` | Saves a message attachment or Mail Drop item to a local file. |
| `create_mail_draft` | Creates a draft — new, reply or forward — with optional attachments. |
| `edit_mail_draft` | Changes any field of a draft created in this session. |
| `send_mail_draft` | Checks then actually sends a draft. Drafts never send without this call. |
| `discard_mail_draft` | Deletes a draft. |
| `update_mail_messages` | Marks messages read/unread or flagged/unflagged, moves them to a folder, or deletes them (moves to Trash — recoverable). |
| `manage_mail_folder` | Creates, renames or deletes a mail folder. |

### icloud-invites

| Tool | What it does |
|---|---|
| `get_invite_events` | Lists your Apple Invites events. |
| `get_invite_event` | One event's details, including guest responses. |
| `preview_invite_link` | Previews an invite link without accepting. |
| `accept_invite_link` | Accepts an invite link. |
| `rsvp_invite` | RSVPs to an event by ID. |
| `create_invite_event` | Creates an invitation event. |
| `publish_invite_event` | Publishes a draft event. |
| `create_invite_link` | Creates a shareable invite link. |
| `cancel_invite_event` | Cancels an event and notifies guests. |

### icloud-contacts

| Tool | What it does |
|---|---|
| `get_contacts` | Lists or searches your iCloud contacts. |
| `get_personal_info` | Reads your own 'me' contact card. |

### icloud-notes

| Tool | What it does |
|---|---|
| `get_note_folders` | Lists your Notes folders and their IDs. |
| `create_note_folder` | Creates a folder, optionally inside another. |
| `update_note_folder` | Renames and/or moves a folder in one call. |
| `delete_note_folder` | Deletes an empty folder (permanent; non-empty folders are refused). |
| `get_notes` | Lists note titles and snippets, in one folder or across all folders. |
| `read_note` | Reads a note's full text and attachment list, by note ID. |
| `add_note` | Creates a note (title, plain-text body) in one folder. |
| `edit_note` | Changes a note's title and/or body text, pins or unpins it, and adds/removes its tags — in one call. |
| `set_checklist_item` | Ticks or unticks a checklist line. |
| `export_note` | Renders a note to HTML, or exports it to a folder. |
| `download_note_attachment` | Saves a note's attachment to a local file. |
| `move_note` | Moves a note to another folder (restores it from Recently Deleted). |
| `delete_note` | Moves a note to Recently Deleted (restorable ~30 days). |

### icloud-drive

| Tool | What it does |
|---|---|
| `list_drive_items` | Browses a folder's contents, or the trash. |
| `get_drive_item` | One file or folder's details (name, type, size, dates, owner). |
| `read_drive_file` | Downloads a file — inline for small text, to a path otherwise. |
| `upload_drive_file` | Uploads a local file to a folder; `overwrite` moves the existing file to trash first (the "rewrite" path). |
| `rename_drive_item` | Renames a file or folder. |
| `move_drive_items` | Moves items to another folder. |
| `create_drive_folder` | Makes a folder. |
| `delete_drive_item` | Moves an item to trash (recoverable; there is no permanent delete). |
| `recover_drive_item` | Recovers an item from trash. |
| `refresh_drive` | Refreshes the root and/or trash listing. |

### icloud-photos

| Tool | What it does |
|---|---|
| `get_photos` | One generic call for photo info — library-wide, per album or recently added, with filters. |
| `get_photo_albums` | Lists albums, including shared ones. |
| `create_photo_album` | Creates an album. |
| `update_photo_album` | Renames an album and/or adds photos to it in one call. |
| `delete_photo_album` | Deletes an album (its photos stay in the library). |
| `update_photo` | Favorites or unfavorites a photo. |
| `delete_photo` | Deletes a photo (moves to Recently Deleted, ~30 days). |
| `upload_photo` | Uploads a local photo to the library or an album. |
| `download_photo` | Downloads a photo to a local path, in a chosen version. |

### icloud-account

| Tool | What it does |
|---|---|
| `get_storage_info` | Your iCloud+ plan, total/used/available storage, usage by type and quota flags. |
| `get_account_devices` | Lists the devices on your Apple account. |
| `get_family_members` | Lists family members and their sharing/parental flags, optionally with photos. |

### icloud-devices

| Tool | What it does |
|---|---|
| `get_devices` | Find My: lists devices with last-known location, battery and capability flags. |
| `play_sound_on_device` | Makes a device play a sound. |
| `display_message_on_device` | Shows a message on a device. |
| `enable_lost_mode` | Locks a device in Lost Mode with a message. |

### icloud-hidemyemail

| Tool | What it does |
|---|---|
| `generate_email_alias` | Generates a candidate Hide My Email address. |
| `reserve_email_alias` | Keeps a generated address, with a label. |
| `update_email_alias` | Changes an alias's label/note, or deactivates/reactivates it. |
| `list_email_aliases` | Lists your Hide My Email addresses. |

All times are ISO 8601 date-times, such as `2026-12-01T09:00:00+00:00`.

**Limitations:** only iCloud calendars are listed — subscribed calendars and calendars from other accounts (Outlook, Exchange) aren't available. Calendar edits apply to a whole repeating series, not single occurrences. Reminders can't be moved between lists, and location alerts can't be removed (the API doesn't allow it). Mail drafts created outside these tools can't be edited or sent through them (the API needs a live draft handle). Drive files can't be overwritten in place — uploading over an existing name moves the old file to trash first. Shared photo albums can't be renamed or added to. Locked notes can't be read or edited. Contacts are read-only. Nothing unrecoverable is exposed: no permanent deletes, no device erase, no permanent Hide My Email deletion.

## 1. Requirements

- **[uv](https://docs.astral.sh/uv/)**, which runs the server and installs its dependencies automatically:
  - macOS: `brew install uv`
  - Windows: `winget install --id=astral-sh.uv -e`, then open a new terminal and restart your agent app.
- An iCloud account with two-factor authentication.

## 2. Credentials (do this once, for every framework)

Create `~/.icloud-assistant/credentials.env`. On Windows, that's `%USERPROFILE%\.icloud-assistant\credentials.env`:

```bash
ICLOUD_USER='you@example.com'
```

- **`ICLOUD_USER`**: your Apple ID email.
- **`ICLOUD_PASSWORD`** (optional): your Apple ID password. The sign-in step below is normally enough, since it saves the password in the system keychain. Set this if the computer has no keychain.

On macOS and Linux, keep the file private:

```bash
chmod 600 ~/.icloud-assistant/credentials.env
```

On Windows, files in your user profile are already private to your account. Save the file as **All files** in Notepad, so it doesn't become `credentials.env.txt`. Any encoding works.

The password gives access to your iCloud data, so never commit the file. Agent apps start MCP servers with only a few safe environment variables, so variables you `export` or `setx` don't reach the server. The file does.

**One-time sign-in (required).** The tools use iCloud's own services, which need your real Apple ID password and a 2FA code — something an MCP server can never ask for over stdin/stdout. Run this once in a terminal:

```bash
icloud-assistant-signin    # or: python -m icloud_assistant.icloud from the plugin folder
```

It signs in, stores the password in the system keychain and saves a trusted session in `~/.pyicloud`, which every server reuses until Apple asks for 2FA again (roughly every two months — the tools will tell you when to run it again).

<details>
<summary>Other places the server looks for credentials</summary>

The first place that sets a variable wins:

1. The server's own environment, for example an `env` block in your agent's MCP config.
2. `$PLUGIN_DATA/credentials.env`: the plugin's data folder in nanobot.
3. `$CLAUDE_PLUGIN_DATA/credentials.env`: the plugin's data folder in Claude Code.
4. `~/.icloud-assistant/credentials.env`
5. `.env` next to `server.py`. Not recommended: your agent can read the plugin folder, and the file travels with it if you share it.

</details>

## 3. Install

Each plugin bundles one MCP server with its skills. Installing the repo's marketplace lists all eleven — install any or all of them.

| Framework | How to install |
|---|---|
| **nanobot** | Plugin: copy the plugin folders you want from [`plugins/`](plugins/) to `~/.nanobot/workspace/plugins/`, then enable them in **Apps → Ready → Agent Plugins** |
| **Claude Code** | Plugin: `claude plugin marketplace add XINGZHILU/icloud-assistant`, then `claude plugin install icloud-calendar@icloud-assistant` (and any of the other ten) |
| **Codex / ChatGPT desktop** | Plugin: `codex plugin marketplace add XINGZHILU/icloud-assistant`, or the config in [`install/codex-config.toml`](install/codex-config.toml) |
| **OpenClaw** | [`install/openclaw.json5`](install/openclaw.json5) |
| **Hermes Agent** | [`install/hermes-config.yaml`](install/hermes-config.yaml) |
| **DeepSeek Harness** | Plugin: see [DeepSeek Harness notes](#deepseek-harness-notes) |
| **Claude Desktop, Cursor, Windsurf, Cline, Gemini CLI** | [`install/mcp-servers.json`](install/mcp-servers.json) |
| **VS Code (Copilot agent mode)** | [`install/vscode-mcp.json`](install/vscode-mcp.json) as `.vscode/mcp.json` |
| **opencode** | [`install/opencode.json`](install/opencode.json) merged into `~/.config/opencode/opencode.json` |

The ready-made config files in [`install/`](install/) register **all eleven servers**; remove the entries you don't want.

**Skills** for non-plugin frameworks: copy the `skills/` folders inside [`plugins/`](plugins/) into that app's skills folder:

| App | Skills folder |
|---|---|
| Codex | `~/.agents/skills/` |
| OpenClaw | `~/.openclaw/skills/` |
| Hermes Agent | `hermes skills install https://raw.githubusercontent.com/XINGZHILU/icloud-assistant/main/plugins/icloud-calendar/skills/calendar-access/SKILL.md` |
| opencode | `~/.config/opencode/skills/` |

Apps without skills still work. The tool descriptions carry most of the guidance.

The config files run the servers straight from GitHub with, for example:

```bash
uvx --from git+https://github.com/XINGZHILU/icloud-assistant icloud-calendar-mcp
```

(The command is `icloud-<service>-mcp` for each service; `icloud-assistant-mcp` runs the all-in-one server.) The first start takes a little longer while `uv` downloads the dependencies.

### DeepSeek Harness notes

DeepSeek Harness only installs packages that declare a bundle, so this repo includes one: [`package.json`](package.json) and [`dsh/cordis.patch.yml`](dsh/cordis.patch.yml). The bundle installs DeepSeek Harness's MCP client, `@deepseek-ai/dsh-mcp-client`, and configures it to start the all-in-one server.

1. Install the server as a command. Use the folder path, or your repo's address:
   ```bash
   uv tool install "/path/to/icloud-assistant"
   ```
   This puts `icloud-assistant-mcp` in `~/.local/bin` (Windows: `%USERPROFILE%\.local\bin`), which is where the bundle looks for it. After pulling changes, run the same command with `--force` to update it.
2. Put your credentials in `~/.icloud-assistant/credentials.env`. The installed command can't see a `.env` in the plugin folder.
3. In DeepSeek Harness, go to **Plugins → Add plugin**, enter the full path to this folder, such as `/Users/you/.../icloud-assistant` (not `~/Users/...`), and click **Install**. A public GitHub repo address works too. A private repo needs DeepSeek Harness to be able to sign in to GitHub.
4. Tools appear as `mcp__icloud-assistant__get_events` and so on.

The MCP client version in `package.json` is pinned to match DeepSeek Harness `0.2.3-alpha.2`. After updating DeepSeek Harness, change it to the same version. To configure the client by hand instead, see [`install/deepseek-harness.patch.yml`](install/deepseek-harness.patch.yml).

### nanobot notes

- nanobot only accepts a bare command name, such as `uv`, in `mcp.json`'s `"command"`. A full path is rejected as an invalid server.
- Never install `mcp>=2` into the Python that runs nanobot. nanobot 0.4.x needs MCP 1.x. The server works with both, because `uv` gives it its own environment.
- Editing any file in an enabled plugin disables it until you review and enable it again in **Apps**. Credentials live outside the plugin folder, so changing them doesn't.
- Logs: `~/.nanobot/logs/gateway.log` (Windows: `%USERPROFILE%\.nanobot\logs\gateway.log`).

## 4. Try it

Ask your agent "what's on my calendar this week?", or invoke a skill directly. In nanobot that's `$calendar-access`.

## Troubleshooting

- **`ICLOUD_USER is not set`** (or similar): `credentials.env` is missing, misnamed or in the wrong folder. The message lists every file the server looked in.
- **Authentication errors from iCloud**: the session needs your real Apple ID password, not an app-specific one. Run `icloud-assistant-signin`.
- **`Calendar '…' not found`** / **`Reminders list '…' not found`** / **`Reminder '…' not found`** / **`Folder '…' not found`** / **`Note '…' not found`**: the ID must match an `id` from `get_calendars`, `get_reminder_lists`, `get_reminders`, `get_note_folders` or `get_notes` exactly.
- **Tools ask for sign-in**: run `icloud-assistant-signin` in a terminal. That means either no password is saved yet, or the trusted session expired and Apple wants a fresh 2FA code.
- **A server doesn't start**: run its `uvx` command in a terminal. If it sits there with no output, the server works: press Ctrl+C. Otherwise it prints the error.
- **`uv` not found**: restart your agent app after installing `uv`, so it picks up the new `PATH`.

## Development

Run a server from a checkout:

```bash
uv run icloud-calendar-mcp   # or any other icloud-<service>-mcp / icloud-assistant-mcp
```

Or install them as commands with `uv tool install .`. Tests: `uv run pytest` (they never reach Apple — every service is faked in memory).

### Adding a feature

1. Create a subpackage, for example `icloud_assistant/email/`, with a `tools.py` of module-level tool functions plus a `register()` that adds them to a server:
   ```python
   TOOLS = (my_tool,)

   def register(mcp) -> None:
       for tool in TOOLS:
           mcp.tool()(tool)
   ```
   Give every tool a detailed docstring and every parameter an `Annotated[..., Field(description=...)]`.
2. Create its server module in [`icloud_assistant/servers/`](icloud_assistant/servers/) (copy an existing one — it's ~20 lines), import it in [`icloud_assistant/server.py`](icloud_assistant/server.py) so the all-in-one server picks it up, and add an entry point in `pyproject.toml`.
3. Read credentials with `icloud_assistant.config.require("NAME")`. It raises an error the agent can pass on if the value is missing. Connect lazily, on the first tool call, so a missing credential for one feature doesn't stop the others.
4. Add new dependencies to `pyproject.toml` **and** to the `--with` lists in each plugin's `mcp.json` and `.mcp.json`.
5. Create its plugin folder under `plugins/icloud-<service>/` (copy an existing one — `plugin.json`, `.claude-plugin/plugin.json`, `mcp.json`, `.mcp.json`, `server.py`, `skills/`) and list it in both marketplace files.
6. Never add a tool that can't be undone — no permanent deletes, no device erase.
7. Bump `version` in `pyproject.toml`, `plugin.json`, `.claude-plugin/plugin.json`, each `plugins/*/plugin.json`, `package.json` and `icloud_assistant/__init__.py`.

## Project layout

```
icloud-assistant/
├── server.py                     All-in-one entry point (every tool on one server)
├── icloud_assistant/
│   ├── app.py                    create_server() factory (MCP SDK 1.x and 2.x)
│   ├── server.py                 Loads every feature and runs the all-in-one server
│   ├── servers/                  One MCP server per service
│   ├── config.py                 Loads credentials with python-dotenv
│   ├── icloud.py                 Shared iCloud sign-in for the pyicloud features
│   ├── calendar/                 iCloud calendars and events
│   ├── reminders/                Apple Reminders lists, reminders, tags, alerts, rules
│   ├── mail/                     iCloud Mail folders, messages, drafts
│   ├── invites/                  Apple Invites events and RSVPs
│   ├── contacts/                 iCloud contacts (read-only)
│   ├── notes/                    Apple Notes folders, notes, tags, checklists
│   ├── drive/                    iCloud Drive browsing, upload, trash
│   ├── photos/                   iCloud Photos and albums
│   ├── devices/                  Find My devices (no erase)
│   ├── hidemyemail/              Hide My Email aliases
│   └── account/                  Storage, devices and family info
├── plugins/                      One plugin folder per service:
│   ├── icloud-calendar/            manifest, mcp.json, server.py, skills/
│   ├── icloud-reminders/           …and ten more the same way
│   ├── icloud-mail/  icloud-invites/  icloud-contacts/
│   ├── icloud-notes/  icloud-drive/  icloud-photos/
│   └── icloud-devices/  icloud-hidemyemail/  icloud-account/
├── skills/                       The all-in-one plugin's skills
├── plugin.json, mcp.json         The all-in-one plugin (nanobot/Codex formats)
├── .claude-plugin/, .mcp.json    Claude Code marketplace and all-in-one plugin
├── .agents/plugins/              Codex marketplace
├── package.json, dsh/            DeepSeek Harness bundle
├── install/                      Config files for every other framework
└── pyproject.toml                Makes the servers installable with uvx
```

## License

MIT
