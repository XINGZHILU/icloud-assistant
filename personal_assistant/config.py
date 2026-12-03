"""Load the server's credentials with python-dotenv.

Agent hosts usually start MCP servers with only a few safe environment
variables, so credentials are read from files. The first place that sets a
variable wins:

1. The server's own environment.
2. ``$PLUGIN_DATA/credentials.env``: the plugin's private data folder in
   nanobot (and Codex, where it passes PLUGIN_DATA).
3. ``$CLAUDE_PLUGIN_DATA/credentials.env``: the plugin's data folder in Claude Code.
4. ``~/.personal-assistant/credentials.env``: works in every host. On Windows
   this is ``%USERPROFILE%\\.personal-assistant\\credentials.env``.
5. ``.env`` in the plugin folder, next to server.py.
"""
import io
import os
from pathlib import Path

from dotenv import load_dotenv

from personal_assistant.app import ToolError

CREDENTIALS_FILE = "credentials.env"
USER_CONFIG_DIR = Path.home() / ".personal-assistant"
PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def env_file_paths() -> list[Path]:
    """The files credentials are read from, in priority order."""
    paths = [
        Path(data_dir) / CREDENTIALS_FILE
        for data_dir in (os.environ.get("PLUGIN_DATA"), os.environ.get("CLAUDE_PLUGIN_DATA"))
        if data_dir
    ]
    paths.append(USER_CONFIG_DIR / CREDENTIALS_FILE)
    paths.append(PLUGIN_ROOT / ".env")
    return paths


def read_text(path: Path) -> str:
    # Windows editors and PowerShell often save with a byte-order mark, or as UTF-16.
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    return data.decode("utf-8-sig")


def load_credentials() -> None:
    """Load KEY=value lines from each env file without overriding variables already set.

    python-dotenv accepts the same format as export.sh: blank lines, # comments,
    an optional leading ``export`` and quotes around the value.
    """
    for path in env_file_paths():
        if path.is_file():
            load_dotenv(stream=io.StringIO(read_text(path)), override=False)


def require(name: str) -> str:
    """Return a credential, or fail with a message the agent can pass on to the user."""
    value = os.environ.get(name)
    if value:
        return value
    raise ToolError(
        f"{name} is not set. Add it to {USER_CONFIG_DIR / CREDENTIALS_FILE} "
        f"(or one of: {', '.join(str(path) for path in env_file_paths())}), then restart the server."
    )


load_credentials()
