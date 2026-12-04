"""Calendar tools: the user's iCloud calendars through pyicloud's Calendar service."""
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import Field
from pyicloud.exceptions import PyiCloudAPIResponseException
from pyicloud.services.calendar import CalendarObject, EventObject
from tzlocal import get_localzone_name

from icloud_assistant.app import ToolError
from icloud_assistant.calendar.calendars import get_calendar_list, find_calendar
from icloud_assistant.calendar.client import get_calendar_service, post_event
from icloud_assistant.calendar.events import (
    EventDict,
    apply_changes,
    event_to_dict,
    new_event_dict,
    split_tz,
    _apple_to_datetime,
)

CalendarId = Annotated[str, Field(
    description=(
        "ID of one of the user's iCloud calendars, exactly as it appears in the "
        "'id' field of get_calendars. This is not the calendar's display name."
    ),
)]
EventId = Annotated[str, Field(
    description=(
        "ID of the event, as returned in the 'id' field by get_events, "
        "add_event or edit_event."
    ),
)]
PeriodStart = Annotated[datetime, Field(
    description=(
        "Start of the time period, inclusive, as an ISO 8601 date-time such as "
        "'2026-12-01T00:00:00+00:00'. Include a UTC offset: a time without one is "
        "treated as the server's local time."
    ),
)]
PeriodEnd = Annotated[datetime, Field(
    description=(
        "End of the time period, exclusive, as an ISO 8601 date-time such as "
        "'2026-12-08T00:00:00+00:00'. Must be later than start. Include a UTC offset."
    ),
)]
EventStart = Annotated[datetime | None, Field(
    description=(
        "When the event starts, as an ISO 8601 date-time such as "
        "'2026-12-10T14:00:00+00:00'. A time without a UTC offset is read in the "
        "server's local time zone. Pass null to leave it unchanged."
    ),
)]
EventEnd = Annotated[datetime | None, Field(
    description=(
        "When the event ends, as an ISO 8601 date-time with a UTC offset, such as "
        "'2026-12-10T15:00:00+00:00'. Must be later than start. "
        "Pass null to leave it unchanged."
    ),
)]
Recurrence = Annotated[str | None, Field(
    description=(
        "How the event repeats, as an iCalendar RRULE value such as "
        "'FREQ=WEEKLY;BYDAY=MO,WE' (every Monday and Wednesday) or "
        "'FREQ=DAILY;INTERVAL=2;COUNT=10' (every other day, ten times). To stop "
        "repeating on a date, add UNTIL: 'FREQ=WEEKLY;UNTIL=20261231T235959Z'. "
        "Pass null for a one-off event, or to leave an existing rule unchanged; "
        "pass an empty string to make a repeating event stop repeating."
    ),
)]
NewAlerts = Annotated[list[int] | None, Field(
    description=(
        "Alerts for the event, as minutes before it starts: [0, 10, 1440] "
        "alerts at the start time, 10 minutes before and one day before. "
        "Pass null or [] for no alerts."
    ),
)]
EditAlerts = Annotated[list[int] | None, Field(
    description=(
        "Alerts for the event, as minutes before it starts: [0, 10, 1440] "
        "alerts at the start time, 10 minutes before and one day before. "
        "Pass null to leave the current alerts unchanged, or [] to remove "
        "them all."
    ),
)]
NewInvitees = Annotated[list[str] | None, Field(
    description=(
        "Email addresses of people to invite to the event, for example "
        "['sam@example.com']; each is sent an iCloud invitation. Pass null "
        "or [] to invite no one."
    ),
)]
EditInvitees = Annotated[list[str] | None, Field(
    description=(
        "Email addresses of the event's invitees, for example "
        "['sam@example.com']; each is sent an iCloud invitation. Pass null "
        "to leave the invitee list unchanged, or [] to remove everyone."
    ),
)]


def _calendar_or_fail(calendar_id: str) -> dict:
    calendar = find_calendar(calendar_id)
    if calendar is None:
        raise ToolError(
            f"Calendar '{calendar_id}' not found. Call get_calendars for the list of calendar IDs."
        )
    return calendar


def _event_or_fail(calendar_id: str, event_id: str) -> dict:
    try:
        return get_calendar_service().get_event_detail(calendar_id, event_id)
    except (IndexError, KeyError, PyiCloudAPIResponseException):
        raise ToolError(f"Event '{event_id}' not found in calendar '{calendar_id}'.")


def _aware(dt: datetime) -> datetime:
    """A comparable instant: naive times are read in the server's local zone."""
    if dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=ZoneInfo(get_localzone_name()))


def get_calendars() -> list[dict]:
    """List the user's iCloud calendars, with the IDs other tools take as calendar_id.

    Call this first when you don't know a calendar's ID, because get_events,
    add_event and edit_event each need an 'id' from this list. IDs are stable;
    display names ('name') are only for showing the user and can be renamed.
    Only iCloud calendars are listed — calendars from other accounts (Outlook,
    Exchange) and local subscribed calendars are not available.
    """
    return [{
        "id": calendar.get("guid"),
        "name": calendar.get("title") or calendar.get("guid"),
        "read_only": bool(calendar.get("readOnly")),
    } for calendar in get_calendar_list()]


def add_calendar(
        title: Annotated[str, Field(
            description=(
                "Name of the new calendar as it appears in the user's Calendar "
                "apps, for example 'Work'."
            ),
        )],
) -> dict:
    """Create a new iCloud calendar.

    This writes to the user's real iCloud account and the calendar syncs to
    all their devices, so only call it when the user has asked for a new
    calendar, and confirm the name with them first if anything is unclear.
    Returns the new calendar's id and name; the id is what get_calendars
    lists and what the event tools take as calendar_id.
    """
    if not title.strip():
        raise ToolError("title must not be empty.")
    calendar = CalendarObject(title=title)
    try:
        get_calendar_service().add_calendar(calendar)
    except PyiCloudAPIResponseException as exc:
        raise ToolError(f"iCloud refused to create calendar '{title}': {exc}")
    return {"id": calendar.guid, "name": calendar.title, "read_only": False}


def remove_calendar(calendar_id: CalendarId) -> dict:
    """Permanently remove an iCloud calendar and every event in it.

    Removing a calendar deletes all of its events with it and cannot be
    undone, so always confirm with the user which calendar to remove before
    calling this — get the id from get_calendars and double-check the name.
    To remove a single event rather than a whole calendar, use delete_event.
    Returns the removed calendar's id and name. Fails if no calendar has
    that id.
    """
    calendar = _calendar_or_fail(calendar_id)
    try:
        get_calendar_service().remove_calendar(calendar_id)
    except PyiCloudAPIResponseException as exc:
        raise ToolError(f"iCloud refused to remove calendar '{calendar_id}': {exc}")
    return {"id": calendar_id, "name": calendar.get("title"), "removed": True}


def get_events(
        calendar_id: CalendarId,
        start: PeriodStart,
        end: PeriodEnd,
) -> list[EventDict]:
    """Read the events in one iCloud calendar between two times.

    Returns one dict per event with its summary (title), start and end times in
    ISO 8601, location, description and id. Repeating events are expanded, so
    each occurrence in the period is listed separately; all occurrences of one
    repeating event share the same id, which refers to the whole series. An
    empty list means the calendar has no events in that period. To see the
    user's whole schedule, call this once per calendar from get_calendars.
    Fails if no calendar has that id.
    """
    _calendar_or_fail(calendar_id)
    service = get_calendar_service()
    lo, hi = _aware(start), _aware(end)
    events = []
    for raw in service.get_events(lo.replace(tzinfo=None), hi.replace(tzinfo=None)):
        if raw.get("pGuid") != calendar_id:
            continue
        parsed = event_to_dict(raw)
        tz = raw.get("tz")
        ev_start = _apple_to_datetime(raw.get("startDate"), tz)
        ev_end = _apple_to_datetime(raw.get("endDate"), tz)
        if ev_start is not None and ev_end is not None:
            if ev_start.tzinfo is None:
                ev_start = ev_start.replace(tzinfo=ZoneInfo(get_localzone_name()))
            if ev_end.tzinfo is None:
                ev_end = ev_end.replace(tzinfo=ZoneInfo(get_localzone_name()))
            if not (ev_start < hi and ev_end > lo):
                continue
        events.append(parsed)
    return events


def add_event(
        calendar_id: CalendarId,
        start: Annotated[datetime, Field(
            description=(
                "When the event starts, as an ISO 8601 date-time such as "
                "'2026-12-10T14:00:00+00:00'. Include a UTC offset: a time without one "
                "is saved in the server's local time zone."
            ),
        )],
        end: Annotated[datetime, Field(
            description=(
                "When the event ends, as an ISO 8601 date-time with a UTC offset, such as "
                "'2026-12-10T15:00:00+00:00'. Must be later than start."
            ),
        )],
        summary: Annotated[str, Field(
            description="Title of the event as it appears in the calendar, for example 'Supervision: Discrete Maths'.",
        )],
        location: Annotated[str, Field(
            description="Where the event takes place, for example 'LT1'. Pass an empty string if there is no location.",
        )],
        description: Annotated[str, Field(
            description="Notes for the event body. Pass an empty string if there are no notes.",
        )],
        recurrence: Recurrence = None,
        alerts: NewAlerts = None,
        invitees: NewInvitees = None,
) -> EventDict:
    """Create a new event in one of the user's iCloud calendars.

    This writes to the user's real calendar and syncs to all their devices, so
    only call it when the user has asked for the event, and confirm the details
    with them first if anything is unclear. Pass recurrence to create a
    repeating event, alerts to attach reminders, and invitees to send iCloud
    invitations — all in the same call. To change an existing event, use
    edit_event. Returns the saved event's details, including its id. Fails if
    no calendar has that id.
    """
    _calendar_or_fail(calendar_id)
    start_wall, start_tz = split_tz(start)
    end_wall, end_tz = split_tz(end)
    if end_wall <= start_wall:
        raise ToolError("end must be later than start.")
    if start_tz != end_tz:
        raise ToolError("start and end must be in the same time zone.")
    event = new_event_dict(
        calendar_id,
        summary=summary,
        start=start_wall,
        end=end_wall,
        tz=start_tz,
        location=location,
        description=description,
        recurrence=recurrence,
        alerts=alerts,
        invitees=invitees,
    )
    post_event(calendar_id, event)
    return event_to_dict(event)


def edit_event(
        calendar_id: CalendarId,
        event_id: EventId,
        summary: Annotated[str | None, Field(
            description="New title for the event. Pass null to leave it unchanged.",
        )] = None,
        start: EventStart = None,
        end: EventEnd = None,
        location: Annotated[str | None, Field(
            description="New location. Pass an empty string to remove it, null to leave it unchanged.",
        )] = None,
        description: Annotated[str | None, Field(
            description="New notes for the event body. Pass an empty string to remove them, null to leave them unchanged.",
        )] = None,
        recurrence: Recurrence = None,
        alerts: EditAlerts = None,
        invitees: EditInvitees = None,
) -> EventDict:
    """Change the details of an existing event in one iCloud calendar.

    Get the event's id from get_events, or reuse the id add_event returned,
    then pass only the fields to change: every parameter left null keeps its
    current value. Several fields can be updated in the same call — for
    example a new start time plus a new set of alerts. alerts replaces the
    event's alarms wholesale and invitees its attendee list; pass [] for
    either to remove them all. For a repeating event, the id refers to the
    whole series and changes apply to every occurrence; this tool cannot
    change one occurrence alone. Call delete_event to delete an event.
    This writes to the user's real calendar, so confirm the changes with them first
    if anything is unclear. Returns the saved event's details. Fails if no calendar
    or event has that id.
    """
    _calendar_or_fail(calendar_id)
    event = _event_or_fail(calendar_id, event_id)
    updated = apply_changes(
        dict(event),
        summary=summary,
        start=start,
        end=end,
        location=location,
        description=description,
        recurrence=recurrence,
        alerts=alerts,
        invitees=invitees,
    )
    post_event(calendar_id, updated, etag=event.get("etag"))
    return event_to_dict(updated)


def delete_event(
        calendar_id: CalendarId,
        event_id: EventId,
) -> EventDict:
    """Permanently delete an event from one iCloud calendar.

    Get the event's id from get_events, or reuse the id add_event returned. For a
    repeating event, the id refers to the whole series and every occurrence is
    deleted; this tool cannot delete one occurrence alone. Deleted events cannot be
    restored, so always confirm with the user which event to delete before calling
    this. Returns the deleted event's details. Fails if no calendar or event has that id.
    """
    _calendar_or_fail(calendar_id)
    event = _event_or_fail(calendar_id, event_id)
    get_calendar_service().remove_event(EventObject(pguid=calendar_id, guid=event_id))
    return event_to_dict(event)


TOOLS = (
    get_calendars, add_calendar, remove_calendar,
    get_events, add_event, edit_event, delete_event,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
