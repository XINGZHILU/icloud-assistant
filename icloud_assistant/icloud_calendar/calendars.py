"""Calendar lookup by ID against the iCloud Calendar service."""

from icloud_assistant.icloud_calendar.client import get_calendar_service


def get_calendar_list() -> list[dict]:
    """The user's iCloud calendars as Apple's raw collection dicts."""
    return get_calendar_service().get_calendars()


def find_calendar(calendar_id: str) -> dict | None:
    """The collection dict whose 'guid' is calendar_id, or None."""
    for calendar in get_calendar_list():
        if calendar.get("guid") == calendar_id:
            return calendar
    return None
