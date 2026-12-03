"""Calendar tools: iCloud calendars over CalDAV, plus the lecture timetable feed."""
from typing import Annotated
from pydantic import Field
from datetime import datetime
import recurring_ical_events
import icalendar
import requests

from personal_assistant.app import mcp, ToolError
from personal_assistant.config import require
from personal_assistant.icloud_calendar.calendars import get_calendar_list, find_calendar
from personal_assistant.icloud_calendar.events import get_event_description, get_description_string

CalendarName = Annotated[str, Field(
    description=(
        "Exact display name of one of the user's iCloud calendars, as returned by "
        "get_calendars (for example 'Academic'). Matching is case-sensitive."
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


@mcp.tool()
def get_calendars() -> list[str]:
    """List the names of the user's iCloud calendars.

    Call this first when you don't know the exact calendar name, because
    get_events and add_event need a name from this list, spelled exactly the same.
    Only iCloud calendars are listed. The user's lecture timetable is a separate
    subscription: read it with get_timetable instead. Calendars from other
    accounts (Outlook, university Exchange) are not available.
    """
    return [name for calendar in get_calendar_list() if (name := calendar.get_display_name())]

@mcp.tool()
def get_events(
        calendar_name: CalendarName,
        start: PeriodStart,
        end: PeriodEnd,
) -> list[str]:
    """Read the events in one iCloud calendar between two times.

    Returns one text block per event with its summary (title), start and end
    times in ISO 8601, location and details. Repeating events are expanded, so
    each occurrence in the period is listed separately. An empty list means the
    calendar has no events in that period. To see the user's whole schedule, call
    this once per calendar from get_calendars and also call get_timetable for
    lectures. Fails if no calendar has exactly that name.
    """
    calendar = find_calendar(calendar_name)
    if calendar is None:
        raise ToolError(f"Calendar '{calendar_name}' not found.")

    events = calendar.search(start=start, end=end, event=True, expand=True)
    return [get_event_description(event) for event in events]

@mcp.tool()
def add_event(
        calendar_name: CalendarName,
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
) -> str:
    """Create a new one-off event in one of the user's iCloud calendars.

    This writes to the user's real calendar and syncs to all their devices, so
    only call it when the user has asked for the event, and confirm the details
    with them first if anything is unclear. It cannot create repeating events,
    invite attendees, set alerts, or edit or delete existing events. It cannot
    write to the lecture timetable. Returns the saved event's details. Fails if
    no calendar has exactly that name.
    """
    calendar = find_calendar(calendar_name)
    if calendar is None:
        raise ToolError(f"Calendar '{calendar_name}' not found.")

    event = calendar.add_event(
        dtstart=start,
        dtend=end,
        summary=summary,
        location=location,
        description=description,
    )

    return f'Successfully created the following event:\n{get_event_description(event)}'

@mcp.tool()
def get_timetable(
    start: PeriodStart,
    end: PeriodEnd,
) -> list[str]:
    """Read the user's university lecture timetable between two times.

    The timetable is a read-only subscription feed, separate from the iCloud
    calendars, so get_calendars and get_events never include it. Returns one text
    block per lecture, practical or class with its summary (course name), start
    and end times, location and details. Weekly sessions are expanded, so each
    occurrence in the period is listed separately. An empty list means nothing is
    timetabled then, for example outside term.
    """
    timetable_url = require("TIMETABLE_ICS_URL").replace("webcal://", "https://", 1)
    timetable = icalendar.Calendar.from_ical(requests.get(timetable_url, timeout=30).content)
    events = []
    for ev in recurring_ical_events.of(timetable).between(start, end):
        events.append(
            get_description_string(
                ev.get('summary'),
                ev.start,
                ev.end,
                ev.get('location'),
                ev.get('description')
            )
        )
    return events

