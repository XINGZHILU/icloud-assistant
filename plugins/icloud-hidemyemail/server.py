"""Run the icloud-hidemyemail MCP server from a plugin folder.

Plugin hosts start this file directly. The Python package is found one of two
ways: in a full checkout of the icloud-assistant repo (the icloud_assistant
folder two levels up), or installed by the --with flags in mcp.json / .mcp.json
for standalone copies of this plugin folder.
"""
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
if (_REPO_ROOT / "icloud_assistant").is_dir():
    sys.path.insert(0, str(_REPO_ROOT))

from icloud_assistant.servers.hidemyemail import main

if __name__ == "__main__":
    main()
