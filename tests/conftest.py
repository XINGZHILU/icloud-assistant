"""Shared fixtures: an in-memory MCP client and fake iCloud services.

Tests never reach Apple: the autouse `no_real_services` fixture makes any attempt
to sign in, open a network session or touch the keychain fail loudly.
"""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pyicloud.services.reminders.models import Reminder, RemindersList

import icloud_assistant.icloud as reminder_client
import icloud_assistant.reminders.reminder_lists as reminder_lists
import icloud_assistant.reminders.tools as reminder_tools
import icloud_assistant.calendar.client as calendar_client
from icloud_assistant.server import mcp


class ToolCallError(Exception):
    """A tool call that came back to the client as an error."""


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def call():
    """Call a tool through the real MCP protocol, in memory. Returns the tool's
    result as JSON data, or raises ToolCallError with the message the agent sees."""
    async def _call(name: str, **arguments):
        async with create_connected_server_and_client_session(mcp) as client:
            result = await client.call_tool(name, arguments)
        if result.isError:
            raise ToolCallError(result.content[0].text)
        data = result.structuredContent
        if data is None:  # tools typed `-> dict` only return JSON text
            data = json.loads(result.content[0].text)
        elif isinstance(data, dict) and set(data) == {"result"}:
            data = data["result"]  # list results are wrapped by the SDK
        return data
    return _call


class FakeKeyring:
    def __init__(self):
        self.passwords = {}

    def get_password(self, service, user):
        return self.passwords.get((service, user))

    def set_password(self, service, user, password):
        self.passwords[(service, user)] = password


@pytest.fixture(autouse=True)
def no_real_services(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A test tried to reach a real service.")

    monkeypatch.setattr(reminder_client, "connect", refuse)
    monkeypatch.setattr(reminder_client, "keyring", FakeKeyring())
    monkeypatch.setattr(calendar_client, "login", refuse)
    reminder_client.login.cache_clear()
    yield
    reminder_client.login.cache_clear()


# --- Reminders -------------------------------------------------------------

class FakeReminders:
    """An in-memory stand-in for pyicloud's RemindersService."""

    def __init__(self):
        self.all_lists = [
            RemindersList(id="List/job", title="Job"),
            RemindersList(id="List/life", title="Life"),
            RemindersList(id="List/folder", title="Folder", is_group=True),
            RemindersList(id="List/gone", title="Gone", deleted=True),
        ]
        self.store: dict[str, Reminder] = {}
        self.updated: list[str] = []
        self.deleted: list[str] = []

    def add(self, **fields) -> Reminder:
        fields.setdefault("id", f"Reminder/{uuid4()}")
        reminder = Reminder(**fields)
        self.store[reminder.id] = reminder
        return reminder

    def lists(self):
        return list(self.all_lists)

    def list_reminders(self, lst, include_completed=False, results_limit=200):
        list_id = lst.id if isinstance(lst, RemindersList) else lst
        return SimpleNamespace(reminders=[
            r for r in self.store.values()
            if r.list_id == list_id and (include_completed or not r.completed)
        ])

    def get(self, reminder_id, *, list_context=None):
        if reminder_id not in self.store:
            raise LookupError(reminder_id)
        return self.store[reminder_id]

    def create(self, list_id, title, desc="", completed=False, due_date=None, priority=0,
               flagged=False, all_day=False, time_zone=None, parent_reminder_id=None):
        return self.add(
            list_id=list_id.id if isinstance(list_id, RemindersList) else list_id,
            title=title, desc=desc, completed=completed, due_date=due_date,
            priority=priority, flagged=flagged, all_day=all_day, time_zone=time_zone,
            parent_reminder_id=parent_reminder_id,
        )

    def update(self, reminder):
        self.updated.append(reminder.id)
        self.store[reminder.id] = reminder

    def delete(self, reminder):
        reminder.deleted = True
        self.deleted.append(reminder.id)


@pytest.fixture
def reminders(monkeypatch) -> FakeReminders:
    """Fake iCloud Reminders, wired in wherever the tools call login()."""
    fake = FakeReminders()
    api = SimpleNamespace(reminders=fake)
    monkeypatch.setattr(reminder_tools, "login", lambda: api)
    monkeypatch.setattr(reminder_lists, "login", lambda: api)
    return fake


# --- Calendar --------------------------------------------------------------

def _apple_date(dt):
    """A 7-element Apple date list (the 7th element isn't parsed back)."""
    return [dt.strftime("%Y%m%d"), dt.year, dt.month, dt.day, dt.hour, dt.minute, 0]


def make_event(calendar_id, guid, summary, start, end, tz="UTC", **extra):
    """A raw Apple-format event dict, as the Calendar service returns it."""
    event = {
        "title": summary,
        "tz": tz,
        "pGuid": calendar_id,
        "guid": guid,
        "startDate": _apple_date(start),
        "endDate": _apple_date(end),
        "localStartDate": _apple_date(start),
        "localEndDate": _apple_date(end),
        "duration": int((end - start).total_seconds() / 60),
        "allDay": False,
        "location": "",
        "url": "",
        "description": "",
        "etag": f"etag-{guid}",
    }
    event.update(extra)
    return event


class FakeCalendarService:
    """An in-memory stand-in for pyicloud's CalendarService (raw dict API)."""

    def __init__(self):
        self.collections = [
            {"guid": "cal-academic", "title": "Academic", "readOnly": False},
            {"guid": "cal-life", "title": "Life", "readOnly": False},
        ]
        self.events: dict[str, dict] = {}
        self.posts: list[dict] = []
        self.removed: list[str] = []
        self._calendar_refresh_url = "https://icloud.example/ca/events"
        self.session = SimpleNamespace(post=self._post)

    @property
    def default_params(self):
        return {"lang": "en-us"}

    def _post(self, url, params=None, json=None):
        self.posts.append({"url": url, "params": params or {}, "json": json})
        return SimpleNamespace(json=lambda: {})

    def add(self, **kwargs):
        event = make_event(**kwargs)
        self.events[event["guid"]] = event
        return event

    def get_calendars(self, as_objs=False):
        return list(self.collections)

    def get_ctag(self, guid):
        if guid in {c["guid"] for c in self.collections}:
            return "ctag-1"
        raise ValueError("ctag not found.")

    def get_events(self, from_dt=None, to_dt=None, period="month", as_objs=False):
        return list(self.events.values())

    def get_event_detail(self, pguid, guid, as_obj=False):
        event = self.events.get(guid)
        if event is None or event["pGuid"] != pguid:
            raise IndexError(guid)
        return event

    def remove_event(self, event):
        self.removed.append(event.guid)
        self.events.pop(event.guid, None)
        return {}


@pytest.fixture
def calendar_account(monkeypatch) -> FakeCalendarService:
    """Fake iCloud Calendar service, served instead of pyicloud's session."""
    fake = FakeCalendarService()
    api = SimpleNamespace(calendar=fake)
    monkeypatch.setattr(calendar_client, "login", lambda: api)
    return fake
