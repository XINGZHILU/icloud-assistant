from datetime import datetime
from typing import TypedDict

from pyicloud.services.reminders import Reminder


class ReminderDict(TypedDict):
    title: str
    notes: str | None
    due: datetime | None
    all_day: bool
    completed: bool
    flagged: bool
    priority: int
    id: str
    list_id: str
    parent: str | None


def reminder_to_dict(r: Reminder) -> ReminderDict:
    return {
        "title": r.title,
        "notes": r.desc or None,
        "due": r.due_date,
        "all_day": r.all_day,
        "completed": r.completed,
        "flagged": r.flagged,
        "priority": r.priority,
        "id": r.id,
        "list_id": r.list_id,
        "parent": r.parent_reminder_id,
    }
