from datetime import date

from caldav.calendarobjectresource import CalendarObjectResource


def get_description_string(
        summary: str | None,
        start: str | date,
        end: str | date | None,
        location: str | None,
        description: str | None
) -> str:
    return f'Summary: {summary}\nStart time: {start}\nEnd time: {end}\nLocation: {location}\nDetails: {description}'

def get_event_description(event: CalendarObjectResource) -> str:
    comp = event.get_icalendar_component()
    summary = str(comp.get("SUMMARY", ""))
    start = comp.start.isoformat()
    end = comp.end.isoformat() if comp.end else "None"
    location = str(comp.get("LOCATION", ""))
    description = str(comp.get("DESCRIPTION", ""))
    return get_description_string(
        summary,
        start,
        end,
        location,
        description
    )
