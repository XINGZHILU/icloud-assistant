"""Calendar tools: iCloud calendars over CalDAV, plus the lecture timetable feed."""
from typing import Annotated, Literal
from pydantic import Field
from datetime import datetime
import recurring_ical_events
import icalendar
import requests
from caldav.lib.error import NotFoundError

from personal_assistant.app import mcp, ToolError
from personal_assistant.config import require
from personal_assistant.icloud_calendar.calendars import get_calendar_list, find_calendar
from personal_assistant.icloud_calendar.events import get_event_dict, get_event_fields

CalendarId = Annotated[str, Field(
    description=(
        "ID of one of the user's iCloud calendars, exactly as it appears in the "
        "'id' field of get_calendars. This is not the calendar's display name."
    ),
)]
EventId = Annotated[str, Field(
    description=(
        "ID (UID) of the event, as returned in the 'id' field by get_events, "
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
        "'2026-12-10T14:00:00+00:00'. Include a UTC offset: a time without one "
        "is saved as a floating time that follows whatever time zone the device is in. "
        "Pass null to leave it unchanged."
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


@mcp.tool()
def get_calendars() -> list[dict[Literal["id", "name"], str]]:
    """List the user's iCloud calendars, with the IDs other tools take as calendar_id.

    Call this first when you don't know a calendar's ID, because get_events,
    add_event and edit_event each need an 'id' from this list. IDs are stable;
    display names ('name') are only for showing the user and can be renamed.
    Only iCloud calendars are listed. The user's lecture timetable is a separate
    subscription: read it with get_timetable instead. Calendars from other
    accounts (Outlook, university Exchange) are not available.
    """
    return [{
        "id": calendar.id,
        "name": name
    } for calendar in get_calendar_list() if (name := calendar.get_display_name())]

@mcp.tool()
def get_events(
        calendar_id: CalendarId,
        start: PeriodStart,
        end: PeriodEnd,
) -> list[dict]:
    """Read the events in one iCloud calendar between two times.

    Returns one dict per event with its summary (title), start and end times in
    ISO 8601, location, description and id. Repeating events are expanded, so
    each occurrence in the period is listed separately; all occurrences of one
    repeating event share the same id, which refers to the whole series. An
    empty list means the calendar has no events in that period. To see the
    user's whole schedule, call this once per calendar from get_calendars and
    also call get_timetable for lectures. Fails if no calendar has that id.
    """
    calendar = find_calendar(calendar_id)
    if calendar is None:
        raise ToolError(
            f"Calendar '{calendar_id}' not found. Call get_calendars for the list of calendar IDs."
        )

    events = calendar.search(start=start, end=end, event=True, expand=True)
    return [get_event_dict(event) for event in events]

@mcp.tool()
def add_event(
        calendar_id: CalendarId,
        start: Annotated[datetime, Field(
            description=(
                "When the event starts, as an ISO 8601 date-time such as "
                "'2026-12-10T14:00:00+00:00'. Include a UTC offset: a time without one "
                "is saved as a floating time that follows whatever time zone the device is in."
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
) -> dict:
    """Create a new event in one of the user's iCloud calendars.

    This writes to the user's real calendar and syncs to all their devices, so
    only call it when the user has asked for the event, and confirm the details
    with them first if anything is unclear. Pass recurrence to create a
    repeating event. It cannot invite attendees or set alerts, and it cannot
    write to the lecture timetable. To change an existing event, use
    edit_event. Returns the saved event's details, including its id. Fails if
    no calendar has that id.
    """
    calendar = find_calendar(calendar_id)
    if calendar is None:
        raise ToolError(
            f"Calendar '{calendar_id}' not found. Call get_calendars for the list of calendar IDs."
        )

    event = calendar.add_event(
        dtstart=start,
        dtend=end,
        summary=summary,
        location=location,
        description=description,
        rrule=recurrence,
    )

    return get_event_dict(event)

@mcp.tool()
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
) -> dict:
    """Change the details of an existing event in one iCloud calendar.

    Get the event's id from get_events, or reuse the id add_event returned,
    then pass only the fields to change: every parameter left null keeps its
    current value. For a repeating event, the id refers to the whole series
    and changes apply to every occurrence; this tool cannot change one
    occurrence alone or delete an event. Call delete_event to delete an event.
    This writes to the user's real calendar, so confirm the changes with them first
    if anything is unclear. Returns the saved event's details. Fails if no calendar
    or event has that id.
    """
    calendar = find_calendar(calendar_id)
    if calendar is None:
        raise ToolError(
            f"Calendar '{calendar_id}' not found. Call get_calendars for the list of calendar IDs."
        )
    try:
        event = calendar.get_event_by_uid(event_id)
    except NotFoundError:
        raise ToolError(f"Event '{event_id}' not found in calendar '{calendar_id}'.")

    component = event.icalendar_component
    for prop, value in {
        "SUMMARY": summary,
        "DTSTART": start,
        "DTEND": end,
        "LOCATION": location,
        "DESCRIPTION": description,
        "RRULE": recurrence,
    }.items():
        if value is not None:
            component.pop(prop, None)
            if value != "":
                component.add(prop, value)
    event.save()

    return get_event_dict(event)

@mcp.tool()
def delete_event(
        calendar_id: CalendarId,
        event_id: EventId,
) -> dict:
    """Permanently delete an event from one iCloud calendar.

    Get the event's id from get_events, or reuse the id add_event returned. For a
    repeating event, the id refers to the whole series and every occurrence is
    deleted; this tool cannot delete one occurrence alone. Deleted events cannot be
    restored, so always confirm with the user which event to delete before calling
    this. Returns the deleted event's details. Fails if no calendar or event has that id.
    """
    calendar = find_calendar(calendar_id)
    if calendar is None:
        raise ToolError(
            f"Calendar '{calendar_id}' not found. Call get_calendars for the list of calendar IDs."
        )
    try:
        event = calendar.get_event_by_uid(event_id)
    except NotFoundError:
        raise ToolError(f"Event '{event_id}' not found in calendar '{calendar_id}'.")

    deleted = get_event_dict(event)
    event.delete()
    return deleted

@mcp.tool()
def get_timetable(
    start: PeriodStart,
    end: PeriodEnd,
) -> list[dict]:
    """Read the user's university lecture timetable between two times.

    The timetable is a read-only subscription feed, separate from the iCloud
    calendars, so get_calendars and get_events never include it. Returns one
    dict per lecture, practical or class with its summary (course name), start
    and end times, location, description and id. Weekly sessions are expanded,
    so each occurrence in the period is listed separately. An empty list means
    nothing is timetabled then, for example outside term.
    """
    timetable_url = require("TIMETABLE_ICS_URL").replace("webcal://", "https://", 1)
    timetable = icalendar.Calendar.from_ical(requests.get(timetable_url, timeout=30).content)
    events = []
    for ev in recurring_ical_events.of(timetable).between(start, end):
        events.append(
            get_event_fields(
                ev.get('summary'),
                ev.start,
                ev.end,
                ev.get('location'),
                ev.get('description'),
                event_id=ev.get('uid'),
            )
        )
    return events
