# iCloud Assistant

Your iCloud, for AI agents: an MCP server, plus skills that tell the agent how to use it. It works with nanobot, Claude Code, Codex, OpenClaw, Hermes Agent, DeepSeek Harness, Claude Desktop, Cursor, VS Code and other MCP clients, on macOS, Windows and Linux.

It currently covers your iCloud calendars, Apple Reminders, Apple Notes and Contacts:

| Tool | What it does |
|---|---|
| `get_calendars` | Lists the IDs and names of your iCloud calendars. |
| `get_events` | Reads events from one iCloud calendar between two times. Repeating events are expanded into individual occurrences. |
| `add_event` | Creates an event (title, start, end, location, notes, optional repetition) in one iCloud calendar. |
| `edit_event` | Changes an existing event's details, by calendar ID and event ID. |
| `delete_event` | Deletes an event from one iCloud calendar, by calendar ID and event ID. |
| `get_reminder_lists` | Lists the IDs, names and reminder counts of your Apple Reminders lists. |
| `get_reminders` | Reads the reminders in one list, optionally including completed ones. |
| `add_reminder` | Creates a reminder (title, notes, due date, priority, flag, subtask) in one list. |
| `update_reminder` | Changes or completes an existing reminder, by reminder ID. |
| `delete_reminder` | Deletes a reminder and its subtasks, by reminder ID. |
| `get_note_folders` | Lists the user's Apple Notes folders and their IDs. |
| `get_notes` | Lists note titles and snippets, in one folder or across all folders. |
| `read_note` | Reads a note's full text, by note ID. |
| `add_note` | Creates a note (title, plain-text body) in one folder. |
| `edit_note` | Replaces a note's title and/or body text, by note ID. |
| `move_note` | Moves a note to another folder, by note ID and folder ID. |
| `delete_note` | Moves a note to Recently Deleted, by note ID. |
| `get_contacts` | Lists or searches your iCloud contacts. |
| `get_personal_info` | Reads your own 'me' contact card. |

All times are ISO 8601 date-times, such as `2026-12-01T09:00:00+00:00`.

**Limitations:** only iCloud calendars are listed — subscribed calendars and calendars from other accounts (Outlook, Exchange) aren't available. The assistant can't invite people or set alerts, and can't edit or delete a single occurrence of a repeating event — changes apply to the whole series. For reminders, it can't move one to another list or set repeating reminders, location alerts or attachments; deleting a reminder is a soft delete you can undo in the Reminders app's Recently Deleted. For notes, it can't create or read attachments, checklists, tables or tags, can't read locked notes, can't permanently delete (deleting moves a note to Recently Deleted, where the user can restore it), and can't edit a note that has attachments — editing replaces the whole note body and flattens it to plain text. Contacts are read-only — they can't be created, changed or deleted.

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

It signs in, stores the password in the system keychain and saves a trusted session in `~/.pyicloud`, which the server then reuses until Apple asks for 2FA again (roughly every two months — the tools will tell you when to run it again). Calendars, reminders and notes all share this one session.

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

Ready-made config files for each framework are in [`install/`](install/).

| Framework | How to install |
|---|---|
| **nanobot** | Plugin: copy this folder to `~/.nanobot/workspace/plugins/icloud-assistant`, then enable it in **Apps → Ready → Agent Plugins** |
| **Claude Code** | Plugin: `claude plugin marketplace add XINGZHILU/personal-assistant`, then `claude plugin install icloud-assistant@icloud-assistant` |
| **Codex / ChatGPT desktop** | Plugin: `codex plugin marketplace add XINGZHILU/personal-assistant`, or the config in [`install/codex-config.toml`](install/codex-config.toml) |
| **OpenClaw** | [`install/openclaw.json5`](install/openclaw.json5) |
| **Hermes Agent** | [`install/hermes-config.yaml`](install/hermes-config.yaml) |
| **DeepSeek Harness** | Plugin: see [DeepSeek Harness notes](#deepseek-harness-notes) |
| **Claude Desktop, Cursor, Windsurf, Cline, Gemini CLI** | [`install/mcp-servers.json`](install/mcp-servers.json) |
| **VS Code (Copilot agent mode)** | [`install/vscode-mcp.json`](install/vscode-mcp.json) as `.vscode/mcp.json` |
| **opencode** | [`install/opencode.json`](install/opencode.json) merged into `~/.config/opencode/opencode.json` |

**Plugins** (nanobot, Claude Code, Codex) bring the server and the skills together. **Everywhere else**, add the server with the config file, then copy [`skills/calendar-access`](skills/calendar-access), [`skills/apple-reminders`](skills/apple-reminders), [`skills/apple-notes`](skills/apple-notes) and [`skills/apple-contacts`](skills/apple-contacts) into that app's skills folder:

| App | Skills folder |
|---|---|
| Codex | `~/.agents/skills/` |
| OpenClaw | `~/.openclaw/skills/` |
| Hermes Agent | `hermes skills install https://raw.githubusercontent.com/XINGZHILU/personal-assistant/main/skills/calendar-access/SKILL.md` |
| opencode | `~/.config/opencode/skills/` |

Apps without skills still work. The tool descriptions carry most of the guidance.

The config files run the server straight from GitHub with:

```bash
uvx --from git+https://github.com/XINGZHILU/personal-assistant icloud-assistant-mcp
```

The first start takes a little longer while `uv` downloads the dependencies.

### DeepSeek Harness notes

DeepSeek Harness only installs packages that declare a bundle, so this repo includes one: [`package.json`](package.json) and [`dsh/cordis.patch.yml`](dsh/cordis.patch.yml). The bundle installs DeepSeek Harness's MCP client, `@deepseek-ai/dsh-mcp-client`, and configures it to start the server.

1. Install the server as a command. Use the folder path, or your repo's address:
   ```bash
   uv tool install "/path/to/icloud-assistant"
   ```
   This puts `icloud-assistant-mcp` in `~/.local/bin` (Windows: `%USERPROFILE%\.local\bin`), which is where the bundle looks for it. After pulling changes, run the same command with `--force` to update it.
2. Put your credentials in `~/.icloud-assistant/credentials.env`. The installed command can't see a `.env` in the plugin folder.
3. In DeepSeek Harness, go to **Plugins → Add plugin**, enter the full path to this folder, such as `/Users/you/.../icloud-assistant` (not `~/Users/...`), and click **Install**. A public GitHub repo address works too. A private repo needs DeepSeek Harness to be able to sign in to GitHub.
4. Tools appear as `mcp__icloud-assistant__get_events` and so on. The skills are registered automatically by the plugin (`dsh/skills.mjs`); invoking them is `/calendar-access`, `/apple-reminders`, `/apple-notes` or `/apple-contacts` — no copying into `~/.dsh/skills` is needed.

The MCP client version in `package.json` is pinned to match DeepSeek Harness `0.2.3-alpha.2`. After updating DeepSeek Harness, change it to the same version. To configure the client by hand instead, see [`install/deepseek-harness.patch.yml`](install/deepseek-harness.patch.yml).

### nanobot notes

- nanobot only accepts a bare command name, such as `uv`, in `mcp.json`'s `"command"`. A full path is rejected as an invalid server.
- Never install `mcp>=2` into the Python that runs nanobot. nanobot 0.4.x needs MCP 1.x. The server works with both, because `uv` gives it its own environment.
- Editing any file in an enabled plugin disables it until you review and enable it again in **Apps**. Credentials live outside the plugin folder, so changing them doesn't.
- Logs: `~/.nanobot/logs/gateway.log` (Windows: `%USERPROFILE%\.nanobot\logs\gateway.log`).

## 4. Try it

Ask your agent "what's on my calendar this week?", or invoke the skill directly. In nanobot that's `$calendar-access`.

## Troubleshooting

- **`ICLOUD_USER is not set`** (or similar): `credentials.env` is missing, misnamed or in the wrong folder. The message lists every file the server looked in.
- **Authentication errors from iCloud**: the session needs your real Apple ID password, not an app-specific one. Run `icloud-assistant-signin`.
- **`Calendar '…' not found`** / **`Reminders list '…' not found`** / **`Reminder '…' not found`** / **`Folder '…' not found`** / **`Note '…' not found`**: the ID must match an `id` from `get_calendars`, `get_reminder_lists`, `get_reminders`, `get_note_folders` or `get_notes` exactly.
- **Reminder or note tools ask for sign-in**: run `icloud-assistant-signin` in a terminal. That means either no password is saved yet, or the trusted session expired and Apple wants a fresh 2FA code.
- **The server doesn't start**: run the `uvx` command above in a terminal. If it sits there with no output, the server works: press Ctrl+C. Otherwise it prints the error.
- **`uv` not found**: restart your agent app after installing `uv`, so it picks up the new `PATH`.

## Development

Run the server from a checkout:

```bash
uv run --no-project --with "mcp>=1.26,<3" --with python-dotenv --with "pyicloud>=2026.11" --with keyring --with tzlocal server.py
```

Or install it as a command with `uv tool install .` and run `icloud-assistant-mcp`.

### Adding a feature

1. Create a subpackage, for example `icloud_assistant/email/`, with a `tools.py` that registers its tools:
   ```python
   from icloud_assistant.app import mcp, ToolError

   @mcp.tool()
   def ...
   ```
   Give every tool a detailed docstring and every parameter an `Annotated[..., Field(description=...)]`.
2. Import it in [`icloud_assistant/server.py`](icloud_assistant/server.py).
3. Read credentials with `icloud_assistant.config.require("NAME")`. It raises an error the agent can pass on if the value is missing. Connect lazily, on the first tool call, so a missing credential for one feature doesn't stop the others.
4. Add new dependencies to `pyproject.toml` **and** to the `--with` lists in `mcp.json` and `.mcp.json`.
5. Add a skill in `skills/<name>/SKILL.md` if the feature needs instructions on when and how to use it.
6. Bump `version` in `pyproject.toml`, `plugin.json`, `.claude-plugin/plugin.json`, `package.json` and `icloud_assistant/__init__.py`.

## Project layout

```
icloud-assistant/
├── server.py                     Entry point that plugin hosts start
├── icloud_assistant/
│   ├── app.py                    The shared MCP server (MCP SDK 1.x and 2.x)
│   ├── server.py                 Loads every feature and runs the server
│   ├── config.py                 Loads credentials with python-dotenv
│   ├── icloud.py                 Shared iCloud sign-in for the pyicloud features
│   ├── calendar/                 Calendar feature: tools, Apple event formatting
│   ├── reminders/                Reminders feature: tools, pyicloud sign-in, formatting
│   ├── notes/                    Notes feature: tools, folders and formatting
│   └── contacts/                 Contacts feature (work in progress)
├── skills/calendar-access/       When and how the agent should use the calendar tools
├── skills/apple-reminders/       When and how the agent should use the reminder tools
├── skills/apple-notes/           When and how the agent should use the note tools
├── skills/apple-contacts/        When and how the agent should use the contact tools
├── plugin.json, mcp.json         nanobot and Codex (Agent Plugins format)
├── .claude-plugin/, .mcp.json    Claude Code plugin and marketplace
├── .agents/plugins/              Codex marketplace
├── package.json, dsh/            DeepSeek Harness bundle
├── install/                      Config files for every other framework
└── pyproject.toml                Makes the server installable with uvx
```

## License

MIT
