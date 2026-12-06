"""What the agent sees: the server's tool list, descriptions and parameter docs."""
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from icloud_assistant.server import mcp

pytestmark = pytest.mark.anyio

EXPECTED_TOOLS = {
    "get_calendars", "add_calendar", "remove_calendar",
    "get_events", "add_event", "edit_event", "delete_event",
    "get_reminder_lists", "get_reminders", "add_reminder", "update_reminder",
    "set_reminder_recurrence", "add_reminder_attachment", "remove_reminder_attachment",
    "delete_reminder",
    "get_note_folders", "create_note_folder", "update_note_folder", "delete_note_folder",
    "get_notes", "read_note", "add_note", "edit_note", "set_checklist_item",
    "export_note", "download_note_attachment", "move_note", "delete_note",
    "get_contacts", "get_personal_info",
    "get_mail_folders", "get_mail_messages", "read_mail_message",
    "download_mail_attachment", "create_mail_draft", "edit_mail_draft",
    "send_mail_draft", "discard_mail_draft", "update_mail_messages",
    "manage_mail_folder",
    "get_invite_events", "get_invite_event", "preview_invite_link", "accept_invite_link",
    "rsvp_invite", "create_invite_event", "publish_invite_event", "create_invite_link",
    "cancel_invite_event",
    "list_drive_items", "get_drive_item", "read_drive_file", "upload_drive_file",
    "rename_drive_item", "move_drive_items", "create_drive_folder", "delete_drive_item",
    "recover_drive_item", "refresh_drive",
    "get_photos", "get_photo_albums", "create_photo_album", "update_photo_album",
    "delete_photo_album", "update_photo", "delete_photo", "upload_photo", "download_photo",
    "get_devices", "play_sound_on_device", "display_message_on_device", "enable_lost_mode",
    "generate_email_alias", "reserve_email_alias", "update_email_alias", "list_email_aliases",
    "get_storage_info", "get_account_devices", "get_family_members",
}


@pytest.fixture
async def tools():
    async with create_connected_server_and_client_session(mcp) as client:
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
        for name, schema in tool.inputSchema.get("properties", {}).items()
        if not schema.get("description")
    ]
    assert missing == []
