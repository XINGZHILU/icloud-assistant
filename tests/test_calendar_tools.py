"""Calendar tools, called through MCP against fake CalDAV calendars and a fake timetable feed."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
import requests

from conftest import ToolCallError

pytestmark = pytest.mark.anyio

UTC = timezone.utc
DEC_10_2PM = datetime(2026, 12, 10, 14, tzinfo=UTC)
DEC_10_3PM = datetime(2026, 12, 10, 15, tzinfo=UTC)


async def test_get_calendars(call, calendar_account):
    assert await call("get_calendars") == [
        {"id": "cal-academic", "name": "Academic"},
        {"id": "cal-life", "name": "Life"},
    ]


async def test_get_events_in_period(call, calendar_account):
    academic = calendar_account["cal-academic"]
    academic.add_event(DEC_10_2PM, DEC_10_3PM, "Supervision", location="LT1", uid="ev-1")
    academic.add_event(datetime(2027, 1, 5, 9, tzinfo=UTC), datetime(2027, 1, 5, 10, tzinfo=UTC), "Later")

    events = await call("get_events", calendar_id="cal-academic",
                        start="2026-12-01T00:00:00+00:00", end="2026-12-31T00:00:00+00:00")

    assert len(events) == 1
    assert events[0]["summary"] == "Supervision"
    assert events[0]["location"] == "LT1"
    assert events[0]["id"] == "ev-1"
    assert datetime.fromisoformat(events[0]["start"]) == DEC_10_2PM


async def test_add_event(call, calendar_account):
    added = await call("add_event", calendar_id="cal-life", summary="Dinner",
                       start="2026-12-10T14:00:00+00:00", end="2026-12-10T15:00:00+00:00",
                       location="", description="Bring wine")

    [event] = calendar_account["cal-life"].events
    assert added["id"] == event.id
    assert str(event.icalendar_component["SUMMARY"]) == "Dinner"
    assert str(event.icalendar_component["DESCRIPTION"]) == "Bring wine"


async def test_edit_event_changes_only_the_fields_passed(call, calendar_account):
    cal = calendar_account["cal-academic"]
    event = cal.add_event(DEC_10_2PM, DEC_10_3PM, "Old title", location="LT1",
                          description="Notes", uid="ev-1")

    edited = await call("edit_event", calendar_id="cal-academic", event_id="ev-1",
                        summary="New title", location="")

    comp = event.icalendar_component
    assert edited["summary"] == "New title"
    assert "LOCATION" not in comp  # empty string removes it
    assert str(comp["DESCRIPTION"]) == "Notes"  # null keeps it
    assert comp.start == DEC_10_2PM
    assert event.saved == 1


async def test_delete_event_returns_what_was_deleted(call, calendar_account):
    cal = calendar_account["cal-academic"]
    cal.add_event(DEC_10_2PM, DEC_10_3PM, "Gone soon", uid="ev-1")

    deleted = await call("delete_event", calendar_id="cal-academic", event_id="ev-1")

    assert deleted["summary"] == "Gone soon"
    assert cal.events == []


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


TIMETABLE = b"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//test//EN
BEGIN:VEVENT
UID:lecture-1
SUMMARY:Algorithms
LOCATION:LT2
DTSTART:20261201T100000Z
DTEND:20261201T110000Z
RRULE:FREQ=WEEKLY;COUNT=4
END:VEVENT
END:VCALENDAR
"""


async def test_timetable_expands_weekly_lectures(call, monkeypatch):
    monkeypatch.setenv("TIMETABLE_ICS_URL", "webcal://timetable.example/feed.ics")
    fetched = []

    def fake_get(url, timeout):
        fetched.append(url)
        return SimpleNamespace(content=TIMETABLE)

    monkeypatch.setattr(requests, "get", fake_get)

    lectures = await call("get_timetable", start="2026-12-01T00:00:00+00:00",
                          end="2026-12-16T00:00:00+00:00")

    assert fetched == ["https://timetable.example/feed.ics"]  # webcal:// rewritten
    assert [datetime.fromisoformat(l["start"]).day for l in lectures] == [1, 8, 15]
    assert {l["summary"] for l in lectures} == {"Algorithms"}
