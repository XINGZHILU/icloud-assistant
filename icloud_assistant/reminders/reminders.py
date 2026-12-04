from datetime import datetime
from typing import Any, TypedDict

from pyicloud.services.reminders import ListRemindersResult, Reminder
from pyicloud.services.reminders.models import (
    DateTrigger,
    EarlyReminder,
    EarlyReminderUnit,
    ImageAttachment,
    LocationTrigger,
    Proximity,
    RecurrenceFrequency,
    RecurrenceRule,
    URLAttachment,
)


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
    tags: list[str]
    early_reminders: list[str]
    urgent: bool
    alarms: list[dict]
    attachments: list[dict]
    recurrence: list[dict]


def _raw_id(record_id: str) -> str:
    """The bare UUID of a CloudKit record name such as 'Reminder/ABC-123'."""
    return record_id.rsplit("/", 1)[-1] if record_id else ""


def _owns(record: Any, reminder_id: str) -> bool:
    """True when a child record (hashtag, alarm, ...) belongs to the reminder."""
    return _raw_id(getattr(record, "reminder_id", "") or "") == _raw_id(reminder_id)


def _early_reminder_text(alert: EarlyReminder) -> str:
    """'6 hours' / '1 day', the same form the tools take as input."""
    count = -alert.count
    unit = "hour" if alert.unit == EarlyReminderUnit.HOURS else "day"
    return f"{count} {unit}" if count == 1 else f"{count} {unit}s"


def _alarm_to_dict(alarm, trigger) -> dict:
    out = {"id": alarm.id, "kind": None}
    if isinstance(trigger, LocationTrigger):
        out.update(
            kind="location",
            title=trigger.title or None,
            address=trigger.address or None,
            latitude=trigger.latitude,
            longitude=trigger.longitude,
            radius=trigger.radius,
            proximity=(
                "arriving" if trigger.proximity == Proximity.ARRIVING else "leaving"
            ),
        )
    elif isinstance(trigger, DateTrigger):
        components = trigger.date_components
        out.update(
            kind="date",
            date_components=(
                components.model_dump(exclude_none=True) if components else None
            ),
        )
    return out


def _attachment_to_dict(attachment) -> dict:
    if isinstance(attachment, URLAttachment):
        return {"id": attachment.id, "kind": "url", "url": attachment.url}
    if isinstance(attachment, ImageAttachment):
        return {
            "id": attachment.id,
            "kind": "image",
            "filename": attachment.filename,
            "file_size": attachment.file_size,
            "width": attachment.width,
            "height": attachment.height,
        }
    return {"id": attachment.id}


def _recurrence_to_dict(rule: RecurrenceRule) -> dict:
    return {
        "id": rule.id,
        "frequency": RecurrenceFrequency(rule.frequency).name.lower(),
        "interval": rule.interval,
        "count": rule.occurrence_count,  # 0 repeats indefinitely
    }


def reminder_to_dict(r: Reminder, related: ListRemindersResult | None = None) -> ReminderDict:
    """Serialise a reminder, plus its tags, alerts, attachments and repeat rule.

    ``related`` is the ListRemindersResult the reminder came from (or a fresh
    list_reminders() result for its list); its child-record maps carry the
    names/URLs the reminder itself only holds as IDs. Anything absent — a
    reminder fetched on its own — serialises as empty lists.
    """
    hashtags = getattr(related, "hashtags", None) or {}
    attachments = getattr(related, "attachments", None) or {}
    rules = getattr(related, "recurrence_rules", None) or {}
    alarms = getattr(related, "alarms", None) or {}
    # Alarm.trigger_id is a bare UUID while the map is keyed by record name.
    triggers = {
        _raw_id(key): value
        for key, value in (getattr(related, "triggers", None) or {}).items()
    }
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
        "tags": [h.name for h in hashtags.values() if _owns(h, r.id)],
        "early_reminders": [_early_reminder_text(a) for a in r.early_reminders],
        "urgent": bool(r.urgent and r.urgent.enabled),
        "alarms": [
            _alarm_to_dict(a, triggers.get(_raw_id(a.trigger_id)))
            for a in alarms.values()
            if _owns(a, r.id)
        ],
        "attachments": [
            _attachment_to_dict(a) for a in attachments.values() if _owns(a, r.id)
        ],
        "recurrence": [
            _recurrence_to_dict(rule) for rule in rules.values() if _owns(rule, r.id)
        ],
    }
