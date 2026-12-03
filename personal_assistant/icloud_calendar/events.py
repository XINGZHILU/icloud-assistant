from datetime import date

from caldav.calendarobjectresource import CalendarObjectResource


def get_event_fields(
        summary: str | None,
        start: date | None,
        end: date | None,
        location: str | None,
        description: str | None,
        event_id: str | None = None,
) -> dict:
    """The fields describing one event, in the shape the tools return."""
    fields = {
        "summary": str(summary or ""),
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "location": str(location or ""),
        "description": str(description or ""),
    }
    if event_id:
        fields["id"] = str(event_id)
    return fields

def get_event_dict(event: CalendarObjectResource) -> dict:
    comp = event.get_icalendar_component()
    return get_event_fields(
        comp.get("SUMMARY"),
        comp.start,
        comp.end,
        comp.get("LOCATION"),
        comp.get("DESCRIPTION"),
        event_id=event.id or comp.get("UID"),
    )
