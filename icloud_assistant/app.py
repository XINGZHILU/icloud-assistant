"""The MCP server factory. Feature modules register their tools on a server."""
from icloud_assistant import __version__

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError


def create_server(name: str, title: str) -> MCPServer:
    """A new MCP server for a group of iCloud tools."""
    return MCPServer(name, title=title, version=__version__)


__all__ = ["create_server", "ToolError"]
