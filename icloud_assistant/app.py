"""The MCP server factory. Feature modules register their tools on a server."""
from icloud_assistant import __version__

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError


def create_server(name: str, title: str) -> FastMCP:
    """A new MCP server for a group of iCloud tools."""
    return FastMCP(name, instructions=title)


__all__ = ["create_server", "ToolError"]
