"""Calendar tools, called through MCP against a fake pyicloud Calendar service."""
from datetime import datetime, timezone

import pytest

from conftest import ToolCallError

pytestmark = pytest.mark.anyio

UTC = timezone.utc
DEC_10_2PM = datetime(2026, 12, 10, 14, tzinfo=UTC)
DEC_10_3PM = datetime(2026, 12, 10, 15, tzinfo=UTC)


async def test_get_calendars(call, calendar_account):
    assert await call("get_calendars") == [
        {"id": "cal-academic", "name": "Academic", "read_only": False},
        {"id": "cal-life", "name": "Life", "read_only": False},
    ]


async def test_get_events_in_period(call, calendar_account):
    calendar_account.add(calendar_id="cal-academic", guid="ev-1",
                         summary="Supervision", start=DEC_10_2PM, end=DEC_10_3PM,
                         location="LT1")
    calendar_account.add(calendar_id="cal-academic", guid="ev-2", summary="Later",
                         start=datetime(2027, 1, 5, 9, tzinfo=UTC),
                         end=datetime(2027, 1, 5, 10, tzinfo=UTC))

    events = await call("get_events", calendar_id="cal-academic",
                        start="2026-12-01T00:00:00+00:00", end="2026-12-31T00:00:00+00:00")

    assert len(events) == 1
    assert events[0]["summary"] == "Supervision"
    assert events[0]["location"] == "LT1"
    assert events[0]["id"] == "ev-1"
    assert datetime.fromisoformat(events[0]["start"]) == DEC_10_2PM


async def test_get_events_skips_other_calendars(call, calendar_account):
    calendar_account.add(calendar_id="cal-life", guid="ev-2", summary="Dinner",
                         start=DEC_10_2PM, end=DEC_10_3PM)

    assert await call("get_events", calendar_id="cal-academic",
                      start="2026-12-01T00:00:00+00:00", end="2026-12-31T00:00:00+00:00") == []


async def test_add_event(call, calendar_account):
    added = await call("add_event", calendar_id="cal-life", summary="Dinner",
                       start="2026-12-10T14:00:00+00:00", end="2026-12-10T15:00:00+00:00",
                       location="", description="Bring wine")

    [post] = calendar_account.posts
    event = post["json"]["Event"]
    assert post["url"].endswith(f"/cal-life/{added['id']}")
    assert event["title"] == "Dinner"
    assert event["description"] == "Bring wine"
    assert event["pGuid"] == "cal-life"
    assert added["summary"] == "Dinner"
    assert added["id"] == event["guid"]


async def test_add_recurring_event(call, calendar_account):
    added = await call("add_event", calendar_id="cal-life", summary="Standup",
                       start="2026-12-10T14:00:00+00:00", end="2026-12-10T14:15:00+00:00",
                       location="", description="", recurrence="FREQ=WEEKLY;COUNT=3")

    event = calendar_account.posts[0]["json"]["Event"]
    assert event["recurrence"] == "FREQ=WEEKLY;COUNT=3"
    assert added["recurrence"] == "FREQ=WEEKLY;COUNT=3"


async def test_edit_event_changes_only_the_fields_passed(call, calendar_account):
    calendar_account.add(calendar_id="cal-academic", guid="ev-1",
                         summary="Old title", start=DEC_10_2PM, end=DEC_10_3PM,
                         location="LT1", description="Notes")

    edited = await call("edit_event", calendar_id="cal-academic", event_id="ev-1",
                        summary="New title", location="")

    [post] = calendar_account.posts
    event = post["json"]["Event"]
    assert edited["summary"] == "New title"
    assert event["title"] == "New title"
    assert event["location"] == ""
    assert event["description"] == "Notes"  # null keeps it
    assert post["params"]["ifMatch"] == "etag-ev-1"  # optimistic concurrency


async def test_edit_event_clearing_recurrence(call, calendar_account):
    calendar_account.add(calendar_id="cal-academic", guid="ev-1",
                         summary="Weekly", start=DEC_10_2PM, end=DEC_10_3PM,
                         recurrence="FREQ=WEEKLY", recurrenceMaster=True)

    await call("edit_event", calendar_id="cal-academic", event_id="ev-1", recurrence="")

    event = calendar_account.posts[0]["json"]["Event"]
    assert "recurrence" not in event
    assert event["recurrenceMaster"] is False


async def test_delete_event_returns_what_was_deleted(call, calendar_account):
    calendar_account.add(calendar_id="cal-academic", guid="ev-1",
                         summary="Gone soon", start=DEC_10_2PM, end=DEC_10_3PM)

    deleted = await call("delete_event", calendar_id="cal-academic", event_id="ev-1")

    assert deleted["summary"] == "Gone soon"
    assert calendar_account.removed == ["ev-1"]


@pytest.mark.parametrize("tool, extra", [
    ("get_events", {"start": "2026-12-01T00:00:00+00:00", "end": "2026-12-31T00:00:00+00:00"}),
    ("edit_event", {"event_id": "ev-1", "summary": "x"}),
    ("delete_event", {"event_id": "ev-1"}),
])
async def test_unknown_calendar_points_to_get_calendars(call, calendar_account, tool, extra):
    with pytest.raises(ToolCallError, match="get_calendars"):
        await call(tool, calendar_id="cal-nope", **extra)


@pytest.mark.parametrize("tool", ["edit_event", "delete_event"])
async def test_unknown_event(call, calendar_account, tool):
    with pytest.raises(ToolCallError, match="not found in calendar"):
        await call(tool, calendar_id="cal-academic", event_id="ev-nope")
