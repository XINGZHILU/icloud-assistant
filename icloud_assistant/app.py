"""The shared MCP server object. Feature modules register their tools on `mcp`."""
from icloud_assistant import __version__

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("icloud-assistant", title="iCloud Assistant", version=__version__)

__all__ = ["mcp", "ToolError"]
