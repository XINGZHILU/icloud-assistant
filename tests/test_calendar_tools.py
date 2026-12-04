"""Calendar tools, called through MCP against a fake pyicloud Calendar service."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import icloud_assistant.calendar.client as calendar_client
from conftest import FakeCalendarService as FakeCalendarServiceBase, ToolCallError

pytestmark = pytest.mark.anyio

UTC = timezone.utc
DEC_10_2PM = datetime(2026, 12, 10, 14, tzinfo=UTC)
DEC_10_3PM = datetime(2026, 12, 10, 15, tzinfo=UTC)


class FakeCalendarService(FakeCalendarServiceBase):
    """The conftest fake, plus pyicloud's add/remove calendar calls."""

    def __init__(self):
        super().__init__()
        self.removed_calendars: list[str] = []

    def add_calendar(self, calendar):
        # Mirror CalendarService.add_calendar's POST to the collections endpoint.
        self.posts.append({
            "url": f"https://icloud.example/ca/collections/{calendar.guid}",
            "params": dict(self.default_params),
            "json": calendar.request_data,
        })
        self.collections.append({
            "guid": calendar.guid, "title": calendar.title, "readOnly": False,
        })
        return {}

    def remove_calendar(self, cal_guid):
        self.posts.append({
            "url": f"https://icloud.example/ca/collections/{cal_guid}",
            "params": {**self.default_params, "methodOverride": "DELETE"},
            "json": {},
        })
        self.removed_calendars.append(cal_guid)
        self.collections = [c for c in self.collections if c["guid"] != cal_guid]
        return {}


@pytest.fixture
def calendar_account(monkeypatch) -> FakeCalendarService:
    """The conftest fixture, served by the subclass above."""
    fake = FakeCalendarService()
    api = SimpleNamespace(calendar=fake)
    monkeypatch.setattr(calendar_client, "login", lambda: api)
    return fake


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


async def test_add_calendar(call, calendar_account):
    added = await call("add_calendar", title="Work")

    assert added["name"] == "Work"
    assert added["id"]
    assert added["read_only"] is False
    assert {"guid": added["id"], "title": "Work", "readOnly": False} in calendar_account.collections
    [post] = calendar_account.posts
    assert post["url"].endswith(f"/{added['id']}")
    assert post["json"]["Collection"]["title"] == "Work"


async def test_remove_calendar(call, calendar_account):
    removed = await call("remove_calendar", calendar_id="cal-life")

    assert removed["id"] == "cal-life"
    assert removed["name"] == "Life"
    assert calendar_account.removed_calendars == ["cal-life"]
    assert [c["guid"] for c in calendar_account.collections] == ["cal-academic"]
    [post] = calendar_account.posts
    assert post["url"].endswith("/cal-life")
    assert post["params"]["methodOverride"] == "DELETE"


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


async def test_add_event_with_alerts_and_invitees(call, calendar_account):
    added = await call("add_event", calendar_id="cal-life", summary="Dinner",
                       start="2026-12-10T14:00:00+00:00", end="2026-12-10T15:00:00+00:00",
                       location="", description="",
                       alerts=[0, 10, 1440], invitees=["sam@example.com"])

    post = calendar_account.posts[0]
    event = post["json"]["Event"]
    assert added["alerts"] == [0, 10, 1440]
    assert added["invitees"] == ["sam@example.com"]

    alarms = event["alarms"]
    assert len(alarms) == 3
    assert post["json"]["Alarm"] == alarms  # payload mirrors the event's alarms
    assert [a["pGuid"] for a in alarms] == [event["guid"]] * 3
    measurements = [a["measurement"] for a in alarms]
    assert measurements[0] == {"before": False, "weeks": 0, "days": 0,
                              "hours": 0, "minutes": 0, "seconds": 0}
    assert measurements[1]["minutes"] == 10 and measurements[1]["before"] is True
    assert measurements[2]["days"] == 1

    [invitee] = event["invitees"]
    assert invitee["email"] == "sam@example.com"
    [payload_invitee] = post["json"]["Invitee"]
    assert payload_invitee["email"] == "sam@example.com"
    assert payload_invitee["pGuid"] == event["guid"]
    assert payload_invitee["guid"] == f"{event['guid']}:sam@example.com"


async def test_edit_event_replaces_alerts_and_invitees(call, calendar_account):
    calendar_account.add(
        calendar_id="cal-academic", guid="ev-1", summary="Old", start=DEC_10_2PM, end=DEC_10_3PM,
        alarms=[{"guid": "ev-1:a1", "pGuid": "ev-1", "messageType": "message",
                 "isLocationBased": False,
                 "measurement": {"before": True, "weeks": 0, "days": 0,
                                 "hours": 0, "minutes": 5, "seconds": 0}}],
        invitees=[{"email": "old@example.com"}])

    edited = await call("edit_event", calendar_id="cal-academic", event_id="ev-1",
                        alerts=[30], invitees=["new@example.com", "two@example.com"])

    assert edited["alerts"] == [30]
    assert edited["invitees"] == ["new@example.com", "two@example.com"]
    post = calendar_account.posts[0]
    event = post["json"]["Event"]
    assert [a["measurement"]["minutes"] for a in event["alarms"]] == [30]
    assert all(a["guid"] != "ev-1:a1" for a in event["alarms"])  # old alarm replaced
    assert [i["email"] for i in event["invitees"]] == ["new@example.com", "two@example.com"]
    assert len(post["json"]["Alarm"]) == 1
    assert len(post["json"]["Invitee"]) == 2


async def test_edit_event_null_keeps_alerts_and_invitees(call, calendar_account):
    alarms = [{"guid": "ev-1:a1", "pGuid": "ev-1", "messageType": "message",
               "isLocationBased": False,
               "measurement": {"before": True, "weeks": 0, "days": 0,
                               "hours": 0, "minutes": 5, "seconds": 0}}]
    invitees = [{"email": "keep@example.com"}]
    calendar_account.add(calendar_id="cal-academic", guid="ev-1", summary="Keep",
                         start=DEC_10_2PM, end=DEC_10_3PM,
                         alarms=alarms, invitees=invitees)

    edited = await call("edit_event", calendar_id="cal-academic", event_id="ev-1",
                        summary="New title")

    post = calendar_account.posts[0]
    event = post["json"]["Event"]
    assert event["alarms"] == alarms
    assert event["invitees"] == invitees
    assert post["json"]["Alarm"] == alarms
    assert edited["alerts"] == [5]
    assert edited["invitees"] == ["keep@example.com"]


async def test_edit_event_empty_list_removes_alerts_and_invitees(call, calendar_account):
    calendar_account.add(
        calendar_id="cal-academic", guid="ev-1", summary="Strip", start=DEC_10_2PM, end=DEC_10_3PM,
        alarms=[{"guid": "ev-1:a1", "pGuid": "ev-1",
                 "measurement": {"before": True, "weeks": 0, "days": 0,
                                 "hours": 0, "minutes": 5, "seconds": 0}}],
        invitees=[{"email": "gone@example.com"}])

    edited = await call("edit_event", calendar_id="cal-academic", event_id="ev-1",
                        alerts=[], invitees=[])

    post = calendar_account.posts[0]
    event = post["json"]["Event"]
    assert event["alarms"] == [] and event["invitees"] == []
    assert post["json"]["Alarm"] == [] and post["json"]["Invitee"] == []
    assert edited["alerts"] == [] and edited["invitees"] == []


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
    ("remove_calendar", {}),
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
