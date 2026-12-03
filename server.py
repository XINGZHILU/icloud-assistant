"""Run the personal-assistant MCP server from a plugin folder.

Plugin hosts (nanobot, Codex, Claude Code) start this file directly. Installed
copies use the `personal-assistant-mcp` command instead; both run the same code.
"""
from personal_assistant.server import main

if __name__ == "__main__":
    main()
