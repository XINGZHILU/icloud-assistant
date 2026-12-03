"""Run the icloud-assistant MCP server from a plugin folder.

Plugin hosts (nanobot, Codex, Claude Code) start this file directly. Installed
copies use the `icloud-assistant-mcp` command instead; both run the same code.
"""
from icloud_assistant.server import main

if __name__ == "__main__":
    main()
