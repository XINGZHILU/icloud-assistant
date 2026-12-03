from typing import TypedDict

from pyicloud.services.reminders import RemindersList

from personal_assistant.apple_reminder.client import login


class RemindersListDict(TypedDict):
    id: str
    title: str
    outstanding: int
    completed: int


def find_list_by_id(list_id: str) -> RemindersList | None:
    for lst in login().reminders.lists():
        if lst.id == list_id:
            return lst
    return None
