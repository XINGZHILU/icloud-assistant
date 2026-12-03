"""Convert Apple's calendar event dicts to the shape the tools return, and back.

Apple carries dates as 7-element lists of wall-clock fields — the time zone lives
in the event's separate `tz` field — and writes take the whole event dict back.
"""
from datetime import datetime
from typing import Any, TypedDict
from uuid import uuid4
from zoneinfo import ZoneInfo

from tzlocal import get_localzone_name

DateList = list  # ["YYYYMMDD", year, month, day, hour, minute, minutes]


class EventDict(TypedDict):
    """An event, as the calendar tools return it."""

    summary: str
    start: str | None
    end: str | None
    location: str
    description: str
    id: str
    calendar_id: str | None
    all_day: bool
    recurrence: str | None


def _apple_to_datetime(value: Any, tz_name: str | None) -> datetime | None:
    """Apple's date list to a datetime in the event's own time zone."""
    if not isinstance(value, (list, tuple)) or len(value) < 6:
        return None
    tz = None
    if tz_name:
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = None
    try:
        return datetime(
            int(value[1]), int(value[2]), int(value[3]),
            int(value[4]), int(value[5]), tzinfo=tz,
        )
    except (TypeError, ValueError):
        return None


def _datetime_to_apple(dt: datetime, is_start: bool) -> DateList:
    """Wall-clock datetime to Apple's date list.

    The last element counts minutes since midnight for start dates, but minutes
    remaining until midnight (midnight = 0) for end dates — the convention
    pyicloud's own encoder uses.
    """
    elapsed = dt.hour * 60 + dt.minute
    minutes = elapsed if is_start else (1440 - elapsed) % 1440
    return [dt.strftime("%Y%m%d"), dt.year, dt.month, dt.day, dt.hour, dt.minute, minutes]


def split_tz(dt: datetime) -> tuple[datetime, str]:
    """Split an input datetime into (naive wall time, IANA zone name).

    A datetime carrying a named zone keeps its zone; a fixed offset or a naive
    time is read in the server's local zone, matching the tools' docstrings.
    """
    key = getattr(dt.tzinfo, "key", None)
    if key:
        return dt.replace(tzinfo=None), key
    local_name = get_localzone_name()
    if dt.tzinfo is None:
        return dt, local_name
    return dt.astimezone(ZoneInfo(local_name)).replace(tzinfo=None), local_name


def event_to_dict(raw: dict) -> EventDict:
    """Apple's raw event dict to the shape the tools return."""
    tz = raw.get("tz")
    all_day = bool(raw.get("allDay"))
    start = _apple_to_datetime(raw.get("startDate"), tz)
    end = _apple_to_datetime(raw.get("endDate"), tz)
    return {
        "summary": str(raw.get("title") or ""),
        "start": start.date().isoformat() if (all_day and start) else (start.isoformat() if start else None),
        "end": end.date().isoformat() if (all_day and end) else (end.isoformat() if end else None),
        "location": str(raw.get("location") or ""),
        "description": str(raw.get("description") or ""),
        "id": str(raw.get("guid") or ""),
        "calendar_id": raw.get("pGuid"),
        "all_day": all_day,
        "recurrence": raw.get("recurrence"),
    }


def new_event_dict(
    pguid: str,
    *,
    summary: str,
    start: datetime,
    end: datetime,
    tz: str,
    location: str,
    description: str,
    recurrence: str | None,
) -> dict:
    """A full Apple-format event dict for a new event.

    Mirrors pyicloud's AppleCalendarEvent fields, plus `description` and
    `recurrence`, which that dataclass doesn't expose on EventObject.
    """
    now = datetime.now()
    created = _datetime_to_apple(now, True)
    event = {
        "title": summary,
        "tz": tz,
        "icon": 0,
        "duration": int((end - start).total_seconds() / 60),
        "allDay": False,
        "pGuid": pguid,
        "guid": str(uuid4()).upper(),
        "startDate": _datetime_to_apple(start, True),
        "endDate": _datetime_to_apple(end, False),
        "localStartDate": _datetime_to_apple(start, True),
        "localEndDate": _datetime_to_apple(end, False),
        "createdDate": created,
        "lastModifiedDate": created,
        "extendedDetailsAreIncluded": True,
        "recurrenceException": False,
        "recurrenceMaster": recurrence is not None,
        "hasAttachments": False,
        "readOnly": False,
        "transparent": False,
        "birthdayIsYearlessBday": False,
        "birthdayShowAsCompany": False,
        "shouldShowJunkUIWhenAppropriate": False,
        "location": location,
        "url": "",
        "description": description,
        "etag": "",
        "alarms": [],
        "attachments": [],
        "invitees": [],
        "changeRecurring": None,
    }
    if recurrence:
        event["recurrence"] = recurrence
    return event


def apply_changes(
    event: dict,
    *,
    summary: str | None,
    start: datetime | None,
    end: datetime | None,
    location: str | None,
    description: str | None,
    recurrence: str | None,
) -> dict:
    """Apply the edit_event fields to a raw event dict fetched with get_event_detail."""
    if summary is not None:
        event["title"] = summary
    if location is not None:
        event["location"] = location
    if description is not None:
        event["description"] = description
    if recurrence is not None:
        if recurrence == "":
            event.pop("recurrence", None)
            event["recurrenceMaster"] = False
        else:
            event["recurrence"] = recurrence
            event["recurrenceMaster"] = True
    if start is not None or end is not None:
        tz_name = event.get("tz") or get_localzone_name()

        def _wall(value):
            parsed = _apple_to_datetime(value, tz_name)
            return parsed.replace(tzinfo=None) if parsed is not None else None

        new_start = split_tz(start)[0] if start is not None else _wall(event.get("startDate"))
        new_end = split_tz(end)[0] if end is not None else _wall(event.get("endDate"))
        if new_start is not None:
            event["startDate"] = _datetime_to_apple(new_start, True)
            event["localStartDate"] = event["startDate"]
        if new_end is not None:
            event["endDate"] = _datetime_to_apple(new_end, False)
            event["localEndDate"] = event["endDate"]
        if new_start is not None and new_end is not None:
            event["duration"] = int((new_end - new_start).total_seconds() / 60)
    event["lastModifiedDate"] = _datetime_to_apple(datetime.now(), True)
    return event
