"""What the agent sees: the server's tool list, descriptions and parameter docs."""
import pytest
from mcp import Client

from icloud_assistant.server import mcp

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    "get_calendars", "get_events", "add_event", "edit_event", "delete_event",
    "get_reminder_lists", "get_reminders", "add_reminder", "update_reminder", "delete_reminder",
    "get_note_folders", "get_notes", "read_note", "add_note", "edit_note",
    "move_note", "delete_note",
    "get_contacts", "get_personal_info",
}


@pytest.fixture
async def tools():
    async with Client(mcp) as client:
        return (await client.list_tools()).tools


async def test_server_registers_every_tool(tools):
    assert {tool.name for tool in tools} == EXPECTED_TOOLS


async def test_every_tool_has_a_description(tools):
    missing = [tool.name for tool in tools if not (tool.description or "").strip()]
    assert missing == []


async def test_every_parameter_has_a_description(tools):
    missing = [
        f"{tool.name}.{name}"
        for tool in tools
        for name, schema in tool.input_schema.get("properties", {}).items()
        if not schema.get("description")
    ]
    assert missing == []
