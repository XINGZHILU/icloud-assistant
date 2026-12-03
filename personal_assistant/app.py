"""The shared MCP server object. Feature modules register their tools on `mcp`."""
from personal_assistant import __version__

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

mcp = MCPServer("personal-assistant", title="Personal Assistant", version=__version__)

__all__ = ["mcp", "ToolError"]
