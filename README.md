# Personal Assistant

A personal assistant for AI agents: an MCP server, plus a skill that tells the agent how to use it. It works with nanobot, Claude Code, Codex, OpenClaw, Hermes Agent, DeepSeek Harness, Claude Desktop, Cursor, VS Code and other MCP clients, on macOS, Windows and Linux.

It currently covers your calendar and reminders:

| Tool | What it does |
|---|---|
| `get_calendars` | Lists the IDs and names of your iCloud calendars. |
| `get_events` | Reads events from one iCloud calendar between two times. Repeating events are expanded into individual occurrences. |
| `add_event` | Creates an event (title, start, end, location, notes, optional repetition) in one iCloud calendar. |
| `edit_event` | Changes an existing event's details, by calendar ID and event ID. |
| `delete_event` | Deletes an event from one iCloud calendar, by calendar ID and event ID. |
| `get_timetable` | Reads your lecture timetable between two times from its `.ical` subscription feed. |
| `get_reminder_lists` | Lists the IDs, names and reminder counts of your Apple Reminders lists. |
| `get_reminders` | Reads the reminders in one list, optionally including completed ones. |
| `add_reminder` | Creates a reminder (title, notes, due date, priority, flag, subtask) in one list. |
| `update_reminder` | Changes or completes an existing reminder, by reminder ID. |
| `delete_reminder` | Deletes a reminder and its subtasks, by reminder ID. |

All times are ISO 8601 date-times, such as `2026-12-01T09:00:00+00:00`.

**Limitations:** subscribed calendars aren't available through iCloud's CalDAV, which is why the timetable has its own tool. Calendars from other accounts (Outlook, Exchange) aren't available. The assistant can't invite people or set alerts, and can't edit or delete a single occurrence of a repeating event — changes apply to the whole series. For reminders, it can't move one to another list or set repeating reminders, location alerts or attachments; deleting a reminder is a soft delete you can undo in the Reminders app's Recently Deleted.

## 1. Requirements

- **[uv](https://docs.astral.sh/uv/)**, which runs the server and installs its dependencies automatically:
  - macOS: `brew install uv`
  - Windows: `winget install --id=astral-sh.uv -e`, then open a new terminal and restart your agent app.
- An iCloud account and, optionally, a lecture timetable subscription URL.

## 2. Credentials (do this once, for every framework)

Create `~/.personal-assistant/credentials.env`. On Windows, that's `%USERPROFILE%\.personal-assistant\credentials.env`:

```bash
ICLOUD_USER='you@example.com'
ICLOUD_APP_PASSWORD='abcd-efgh-ijkl-mnop'
TIMETABLE_ICS_URL='https://.../calendar.ical'
```

- **`ICLOUD_USER`**: your Apple ID email.
- **`ICLOUD_APP_PASSWORD`**: an app-specific password, not your Apple ID password. Create one at appleid.apple.com under **Sign-In and Security → App-Specific Passwords**. Needed by the calendar tools.
- **`TIMETABLE_ICS_URL`**: in the Calendar app, right-click the timetable → **Get Info** → **Subscription URL**. A `webcal://` URL is fine.
- **`ICLOUD_PASSWORD`** (optional): your real Apple ID password, used only by the reminder tools — the sign-in step below is normally enough, since it saves the password in the system keychain. Set this if the computer has no keychain.

On macOS and Linux, keep the file private:

```bash
chmod 600 ~/.personal-assistant/credentials.env
```

On Windows, files in your user profile are already private to your account. Save the file as **All files** in Notepad, so it doesn't become `credentials.env.txt`. Any encoding works.

The URL contains a private token and the password gives access to your iCloud data, so never commit either. Agent apps start MCP servers with only a few safe environment variables, so variables you `export` or `setx` don't reach the server. The file does.

**Reminders need a separate one-time sign-in.** Apple Reminders live in iCloud's CloudKit service, which rejects app-specific passwords, so the server needs your real Apple ID password and a 2FA code — something an MCP server can never ask for over stdin/stdout. Run this once in a terminal:

```bash
personal-assistant-signin    # or: python -m personal_assistant.apple_reminder.client from the plugin folder
```

It signs in, stores the password in the system keychain and saves a trusted session in `~/.pyicloud`, which the server then reuses until Apple asks for 2FA again (roughly every two months — the reminder tools will tell you when to run it again). If you only want calendars, skip this; the calendar tools work without it.

<details>
<summary>Other places the server looks for credentials</summary>

The first place that sets a variable wins:

1. The server's own environment, for example an `env` block in your agent's MCP config.
2. `$PLUGIN_DATA/credentials.env`: the plugin's data folder in nanobot.
3. `$CLAUDE_PLUGIN_DATA/credentials.env`: the plugin's data folder in Claude Code.
4. `~/.personal-assistant/credentials.env`
5. `.env` next to `server.py`. Not recommended: your agent can read the plugin folder, and the file travels with it if you share it.

</details>

## 3. Install

Ready-made config files for each framework are in [`install/`](install/).

| Framework | How to install |
|---|---|
| **nanobot** | Plugin: copy this folder to `~/.nanobot/workspace/plugins/personal-assistant`, then enable it in **Apps → Ready → Agent Plugins** |
| **Claude Code** | Plugin: `claude plugin marketplace add XINGZHILU/personal-assistant`, then `claude plugin install personal-assistant@personal-assistant` |
| **Codex / ChatGPT desktop** | Plugin: `codex plugin marketplace add XINGZHILU/personal-assistant`, or the config in [`install/codex-config.toml`](install/codex-config.toml) |
| **OpenClaw** | [`install/openclaw.json5`](install/openclaw.json5) |
| **Hermes Agent** | [`install/hermes-config.yaml`](install/hermes-config.yaml) |
| **DeepSeek Harness** | Plugin: see [DeepSeek Harness notes](#deepseek-harness-notes) |
| **Claude Desktop, Cursor, Windsurf, Cline, Gemini CLI** | [`install/mcp-servers.json`](install/mcp-servers.json) |
| **VS Code (Copilot agent mode)** | [`install/vscode-mcp.json`](install/vscode-mcp.json) as `.vscode/mcp.json` |

**Plugins** (nanobot, Claude Code, Codex) bring the server and the skills together. **Everywhere else**, add the server with the config file, then copy [`skills/calendar-access`](skills/calendar-access) and [`skills/apple-reminders`](skills/apple-reminders) into that app's skills folder:

| App | Skills folder |
|---|---|
| Codex | `~/.agents/skills/` |
| OpenClaw | `~/.openclaw/skills/` |
| Hermes Agent | `hermes skills install https://raw.githubusercontent.com/XINGZHILU/personal-assistant/main/skills/calendar-access/SKILL.md` |

Apps without skills still work. The tool descriptions carry most of the guidance.

The config files run the server straight from GitHub with:

```bash
uvx --from git+https://github.com/XINGZHILU/personal-assistant personal-assistant-mcp
```

The first start takes a little longer while `uv` downloads the dependencies.

### DeepSeek Harness notes

DeepSeek Harness only installs packages that declare a bundle, so this repo includes one: [`package.json`](package.json) and [`dsh/cordis.patch.yml`](dsh/cordis.patch.yml). The bundle installs DeepSeek Harness's MCP client, `@deepseek-ai/dsh-mcp-client`, and configures it to start the server.

1. Install the server as a command. Use the folder path, or your repo's address:
   ```bash
   uv tool install "/path/to/personal-assistant"
   ```
   This puts `personal-assistant-mcp` in `~/.local/bin` (Windows: `%USERPROFILE%\.local\bin`), which is where the bundle looks for it. After pulling changes, run the same command with `--force` to update it.
2. Put your credentials in `~/.personal-assistant/credentials.env`. The installed command can't see a `.env` in the plugin folder.
3. In DeepSeek Harness, go to **Plugins → Add plugin**, enter the full path to this folder, such as `/Users/you/.../personal-assistant` (not `~/Users/...`), and click **Install**. A public GitHub repo address works too. A private repo needs DeepSeek Harness to be able to sign in to GitHub.
4. Tools appear as `mcp__personal-assistant__get_events` and so on. The `calendar-access` skill is registered automatically by the plugin (`dsh/skills.mjs`); invoking it is `/calendar-access` — no copying into `~/.dsh/skills` is needed.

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
- **Authentication errors from iCloud**: use an app-specific password. Your Apple ID password won't work.
- **`Calendar '…' not found`** / **`Reminders list '…' not found`** / **`Reminder '…' not found`**: the ID must match an `id` from `get_calendars`, `get_reminder_lists` or `get_reminders` exactly.
- **Reminder tools ask for sign-in**: run `personal-assistant-signin` in a terminal. That means either no password is saved yet, or the trusted session expired and Apple wants a fresh 2FA code.
- **The server doesn't start**: run the `uvx` command above in a terminal. If it sits there with no output, the server works: press Ctrl+C. Otherwise it prints the error.
- **`uv` not found**: restart your agent app after installing `uv`, so it picks up the new `PATH`.

## Development

Run the server from a checkout:

```bash
uv run --no-project --with "mcp>=1.26,<3" --with "caldav>=3,<4" --with "icalendar>=6" --with "recurring-ical-events>=3" --with requests --with python-dotenv --with "pyicloud>=2026.11" --with keyring --with tzlocal server.py
```

Or install it as a command with `uv tool install .` and run `personal-assistant-mcp`.

### Adding a feature

1. Create a subpackage, for example `personal_assistant/email/`, with a `tools.py` that registers its tools:
   ```python
   from personal_assistant.app import mcp, ToolError

   @mcp.tool()
   def ...
   ```
   Give every tool a detailed docstring and every parameter an `Annotated[..., Field(description=...)]`.
2. Import it in [`personal_assistant/server.py`](personal_assistant/server.py).
3. Read credentials with `personal_assistant.config.require("NAME")`. It raises an error the agent can pass on if the value is missing. Connect lazily, on the first tool call, so a missing credential for one feature doesn't stop the others.
4. Add new dependencies to `pyproject.toml` **and** to the `--with` lists in `mcp.json` and `.mcp.json`.
5. Add a skill in `skills/<name>/SKILL.md` if the feature needs instructions on when and how to use it.
6. Bump `version` in `pyproject.toml`, `plugin.json`, `.claude-plugin/plugin.json`, `package.json` and `personal_assistant/__init__.py`.

## Project layout

```
personal-assistant/
├── server.py                     Entry point that plugin hosts start
├── personal_assistant/
│   ├── app.py                    The shared MCP server (MCP SDK 1.x and 2.x)
│   ├── server.py                 Loads every feature and runs the server
│   ├── config.py                 Loads credentials with python-dotenv
│   ├── icloud_calendar/          Calendar feature: tools, CalDAV client, formatting
│   └── apple_reminder/           Reminders feature: tools, pyicloud sign-in, formatting
├── skills/calendar-access/       When and how the agent should use the calendar tools
├── skills/apple-reminders/       When and how the agent should use the reminder tools
├── plugin.json, mcp.json         nanobot and Codex (Agent Plugins format)
├── .claude-plugin/, .mcp.json    Claude Code plugin and marketplace
├── .agents/plugins/              Codex marketplace
├── package.json, dsh/            DeepSeek Harness bundle
├── install/                      Config files for every other framework
└── pyproject.toml                Makes the server installable with uvx
```

## License

MIT
