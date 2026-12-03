from caldav.collection import Calendar

from personal_assistant.icloud_calendar.client import get_principal


def get_calendar_list() -> list[Calendar]:
    return get_principal().calendars()

def find_calendar(calendar_id: str) -> Calendar | None:
    for calendar in get_calendar_list():
        if calendar.id == calendar_id:
            return calendar
    return None
