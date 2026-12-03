"""Reminders tools, called through MCP against a fake iCloud."""
from datetime import datetime, timezone

import pytest

from conftest import ToolCallError

pytestmark = pytest.mark.anyio


# --- get_reminder_lists / get_reminders ---------------------------------------

async def test_lists_skip_folders_and_deleted_lists_and_count_reminders(call, reminders):
    reminders.add(list_id="List/job", title="Open")
    reminders.add(list_id="List/job", title="Done", completed=True)
    reminders.add(list_id="List/job", title="Binned", deleted=True)

    lists = await call("get_reminder_lists")

    assert lists == [
        {"id": "List/job", "title": "Job", "outstanding": 1, "completed": 1},
        {"id": "List/life", "title": "Life", "outstanding": 0, "completed": 0},
    ]


async def test_get_reminders_returns_open_ones_unless_asked(call, reminders):
    reminders.add(list_id="List/job", title="Open")
    reminders.add(list_id="List/job", title="Done", completed=True)
    reminders.add(list_id="List/life", title="Other list")

    open_only = await call("get_reminders", list_id="List/job")
    everything = await call("get_reminders", list_id="List/job", include_completed=True)

    assert [r["title"] for r in open_only] == ["Open"]
    assert sorted(r["title"] for r in everything) == ["Done", "Open"]


async def test_get_reminders_unknown_list_points_to_get_reminder_lists(call, reminders):
    with pytest.raises(ToolCallError, match="get_reminder_lists"):
        await call("get_reminders", list_id="List/nope")


# --- add_reminder --------------------------------------------------------------

async def test_add_plain_reminder(call, reminders):
    added = await call("add_reminder", list_id="List/job", title="Send CV")

    stored = reminders.store[added["id"]]
    assert (stored.list_id, stored.title, stored.due_date, stored.all_day) == ("List/job", "Send CV", None, False)


async def test_add_timed_reminder_attaches_the_time_zone(call, reminders):
    added = await call("add_reminder", list_id="List/job", title="Call",
                       due_date="2026-12-10T09:00:00", time_zone="Asia/Shanghai")

    stored = reminders.store[added["id"]]
    assert stored.time_zone == "Asia/Shanghai"
    assert stored.due_date.astimezone(timezone.utc) == datetime(2026, 12, 10, 1, 0, tzinfo=timezone.utc)


async def test_add_timed_reminder_defaults_to_the_servers_zone(call, reminders, monkeypatch):
    import personal_assistant.apple_reminder.tools as tools
    monkeypatch.setattr(tools, "get_localzone_name", lambda: "Europe/London")

    added = await call("add_reminder", list_id="List/job", title="Call", due_date="2026-07-01T09:00:00")

    stored = reminders.store[added["id"]]
    assert stored.time_zone == "Europe/London"
    assert stored.due_date.astimezone(timezone.utc).hour == 8  # BST is UTC+1


async def test_add_all_day_reminder_is_floating_midnight_utc(call, reminders):
    added = await call("add_reminder", list_id="List/job", title="Essay",
                       due_date="2026-12-10T15:30:00", all_day=True, time_zone="Asia/Shanghai")

    stored = reminders.store[added["id"]]
    assert stored.all_day is True
    assert stored.time_zone is None
    assert stored.due_date == datetime(2026, 12, 10, tzinfo=timezone.utc)


async def test_add_subtask_must_be_in_the_same_list(call, reminders):
    parent = reminders.add(list_id="List/life", title="Parent")

    with pytest.raises(ToolCallError, match="not in list"):
        await call("add_reminder", list_id="List/job", title="Child", parent_reminder_id=parent.id)


async def test_add_subtask(call, reminders):
    parent = reminders.add(list_id="List/job", title="Parent")

    added = await call("add_reminder", list_id="List/job", title="Child", parent_reminder_id=parent.id)

    assert added["parent"] == parent.id


@pytest.mark.parametrize("arguments, message", [
    ({"list_id": "List/nope"}, "get_reminder_lists"),
    ({"list_id": "List/gone"}, "get_reminder_lists"),
    ({"list_id": "List/job", "due_date": "2026-12-10T09:00:00", "time_zone": "Mars/Base"}, "Unknown time zone"),
    ({"list_id": "List/job", "parent_reminder_id": "Reminder/nope"}, "get_reminders"),
])
async def test_add_reminder_errors(call, reminders, arguments, message):
    with pytest.raises(ToolCallError, match=message):
        await call("add_reminder", title="x", **arguments)
    assert reminders.store == {}  # nothing was created


async def test_add_reminder_rejects_invalid_priority(call, reminders):
    with pytest.raises(ToolCallError):
        await call("add_reminder", list_id="List/job", title="x", priority=3)


# --- update_reminder -----------------------------------------------------------

async def test_update_changes_only_the_fields_passed(call, reminders):
    r = reminders.add(list_id="List/job", title="Old", desc="Keep me", priority=5,
                      due_date=datetime(2026, 12, 10, 1, tzinfo=timezone.utc), time_zone="Asia/Shanghai")

    updated = await call("update_reminder", reminder_id=r.id, title="New", flagged=True)

    assert updated["title"] == "New"
    assert updated["flagged"] is True
    stored = reminders.store[r.id]
    assert (stored.desc, stored.priority, stored.time_zone) == ("Keep me", 5, "Asia/Shanghai")
    assert stored.due_date == datetime(2026, 12, 10, 1, tzinfo=timezone.utc)
    assert reminders.updated == [r.id]


async def test_update_completing_lets_pyicloud_stamp_the_time(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    await call("update_reminder", reminder_id=r.id, completed=True)

    stored = reminders.store[r.id]
    assert stored.completed is True
    assert stored.completed_date is None


async def test_update_completed_again_keeps_the_original_completion_time(call, reminders):
    done_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    r = reminders.add(list_id="List/job", title="Task", completed=True, completed_date=done_at)

    await call("update_reminder", reminder_id=r.id, completed=True)

    assert reminders.store[r.id].completed_date == done_at


async def test_update_new_due_date_uses_the_reminders_own_zone(call, reminders):
    r = reminders.add(list_id="List/job", title="Task", time_zone="Asia/Shanghai")

    await call("update_reminder", reminder_id=r.id, due_date="2026-12-10T09:00:00")

    stored = reminders.store[r.id]
    assert stored.due_date.astimezone(timezone.utc) == datetime(2026, 12, 10, 1, tzinfo=timezone.utc)
    assert stored.time_zone == "Asia/Shanghai"


async def test_update_timed_to_all_day_keeps_the_local_day(call, reminders):
    # 01:00 on 10 Dec in Shanghai is still 9 Dec in UTC.
    r = reminders.add(list_id="List/job", title="Task", time_zone="Asia/Shanghai",
                      due_date=datetime(2026, 12, 9, 17, tzinfo=timezone.utc))

    await call("update_reminder", reminder_id=r.id, all_day=True)

    stored = reminders.store[r.id]
    assert stored.all_day is True
    assert stored.due_date == datetime(2026, 12, 10, tzinfo=timezone.utc)
    assert stored.time_zone is None


async def test_update_clear_due_date(call, reminders):
    r = reminders.add(list_id="List/job", title="Task", all_day=True,
                      due_date=datetime(2026, 12, 10, tzinfo=timezone.utc))

    updated = await call("update_reminder", reminder_id=r.id, clear_due_date=True)

    assert updated["due"] is None
    assert reminders.store[r.id].all_day is False


async def test_update_unknown_or_deleted_reminder(call, reminders):
    binned = reminders.add(list_id="List/job", title="Binned", deleted=True)

    for reminder_id in ["Reminder/nope", binned.id]:
        with pytest.raises(ToolCallError, match="get_reminders"):
            await call("update_reminder", reminder_id=reminder_id, title="x")
    assert reminders.updated == []


# --- delete_reminder -----------------------------------------------------------

async def test_delete_removes_the_reminder_and_its_subtasks(call, reminders):
    parent = reminders.add(list_id="List/job", title="Parent")
    child = reminders.add(list_id="List/job", title="Child", parent_reminder_id=parent.id)
    done_child = reminders.add(list_id="List/job", title="Done child", completed=True,
                               parent_reminder_id=parent.id)
    other = reminders.add(list_id="List/job", title="Unrelated")

    deleted = await call("delete_reminder", reminder_id=parent.id)

    assert deleted["title"] == "Parent"
    assert set(reminders.deleted) == {parent.id, child.id, done_child.id}
    assert not reminders.store[other.id].deleted


async def test_delete_unknown_reminder(call, reminders):
    with pytest.raises(ToolCallError, match="get_reminders"):
        await call("delete_reminder", reminder_id="Reminder/nope")
    assert reminders.deleted == []
