from caldav.collection import Calendar

from personal_assistant.icloud_calendar.client import get_principal


def get_calendar_list() -> list[Calendar]:
    return get_principal().calendars()

def find_calendar(calendar_name: str) -> Calendar | None:
    for calendar in get_calendar_list():
        if calendar.get_display_name() == calendar_name:
            return calendar
    return None
