"""Apple Reminders tools: the user's iCloud reminder lists and reminders, through pyicloud."""
import re
from datetime import datetime, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pyicloud.services.reminders import ListRemindersResult, Reminder, RemindersList
from pyicloud.services.reminders.models import (
    EarlyReminder,
    EarlyReminderUnit,
    Proximity,
    RecurrenceFrequency,
)
from tzlocal import get_localzone_name

from icloud_assistant.icloud import login
from icloud_assistant.reminders.reminder_lists import RemindersListDict, find_list_by_id
from icloud_assistant.reminders.reminders import ReminderDict, reminder_to_dict

ListId = Annotated[str, Field(
    description=(
        "ID of one of the user's reminder lists, exactly as it appears in the 'id' field "
        "of get_reminder_lists. This is not the list's display name."
    ),
)]
ReminderId = Annotated[str, Field(
    description="ID of the reminder, as returned in the 'id' field by get_reminders or add_reminder.",
)]
DueDate = Annotated[datetime | None, Field(
    description=(
        "When the reminder is due, as an ISO 8601 date-time such as '2026-12-10T09:00:00'. "
        "A time without a UTC offset is read in time_zone. For an all-day reminder only "
        "the date part is used."
    ),
)]
AllDay = Annotated[bool, Field(
    description="True for a reminder due on a day with no particular time.",
)]
TimeZone = Annotated[str | None, Field(
    description=(
        "IANA time zone for due_date, such as 'Europe/London'. Pass null to use the "
        "reminder's current zone, or the server's own zone for a new reminder."
    ),
)]
Priority = Annotated[Literal[0, 1, 5, 9], Field(
    description="Priority as Apple stores it: 0 none, 1 high, 5 medium, 9 low.",
)]
EarlyReminders = Annotated[list[str] | None, Field(
    description=(
        "Early alerts that fire before the due date, each a duration such as '6 hours', "
        "'1 day' or '2 days' — iCloud stores these only in whole hours or days. "
        "On update, null leaves them unchanged and [] removes them all."
    ),
)]
Urgent = Annotated[bool | None, Field(
    description=(
        "The iOS 'Urgent' alert, which breaks through Focus modes. iCloud only exposes "
        "the account id it needs on a reminder the Reminders app itself marked Urgent, "
        "so this fails unless some reminder has been marked Urgent in the app first. "
        "Pass null to leave it unchanged."
    ),
)]
LocationTitle = Annotated[str | None, Field(
    description="Display name of the place for a location alert, such as 'Work' or 'Tesco'.",
)]
LocationAddress = Annotated[str | None, Field(
    description=(
        "Postal address shown on the reminder for a location alert. It is display text "
        "only — the API cannot geocode it, so the alert fires at location_latitude and "
        "location_longitude."
    ),
)]
LocationLatitude = Annotated[float | None, Field(
    description=(
        "Latitude of a location alert's centre. Must be given together with "
        "location_longitude — an address alone is never geocoded."
    ),
)]
LocationLongitude = Annotated[float | None, Field(
    description=(
        "Longitude of a location alert's centre. Must be given together with "
        "location_latitude. Location alerts cannot be removed through these tools."
    ),
)]
LocationRadius = Annotated[float, Field(
    description="Radius in metres around the location that triggers the alert. Defaults to 100.",
)]
LocationProximity = Annotated[Literal["arriving", "leaving"], Field(
    description="Whether the location alert fires on 'arriving' at or 'leaving' the place.",
)]

_FREQUENCIES = {
    "daily": RecurrenceFrequency.DAILY,
    "weekly": RecurrenceFrequency.WEEKLY,
    "monthly": RecurrenceFrequency.MONTHLY,
    "yearly": RecurrenceFrequency.YEARLY,
}

_EARLY_REMINDER_PATTERN = re.compile(r"^\s*(\d+)\s*(hours?|days?)\s*$", re.IGNORECASE)


def _get_list(list_id: str) -> RemindersList:
    lst = find_list_by_id(list_id)
    if lst is None or lst.deleted:
        raise ToolError(
            f"Reminders list '{list_id}' not found. Call get_reminder_lists for the list IDs."
        )
    return lst


def _zone_key(lst: RemindersList | None) -> tuple[str, str, str | None]:
    if lst is None:
        return "private", "Reminders", None
    return lst.scope, lst.zone_name, lst.zone_owner


def _get_reminder(reminder_id: str, list_context: RemindersList | None = None) -> Reminder:
    """Fetch a reminder by id. Plain get() only searches the private zone, so
    reminders in shared lists also need a lookup in each discovered zone."""
    api = login()
    zones = {_zone_key(list_context)}
    contexts = [list_context]
    for lst in api.reminders.lists():
        if lst.deleted or lst.is_group or _zone_key(lst) in zones:
            continue
        zones.add(_zone_key(lst))
        contexts.append(lst)
    for ctx in contexts:
        try:
            reminder = api.reminders.get(reminder_id, list_context=ctx)
        except LookupError:
            continue
        if not reminder.deleted:
            return reminder
    raise ToolError(f"Reminder '{reminder_id}' not found. Call get_reminders for reminder IDs.")


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ToolError(f"Unknown time zone '{name}'. Use an IANA name such as 'Europe/London'.")


def _due_fields(
        due_date: datetime, all_day: bool, time_zone: str | None
) -> tuple[datetime, str | None]:
    """The (due_date, time_zone) pair to store.

    pyicloud reads a time without a zone as UTC, so a timed reminder gets its zone
    attached. All-day reminders are floating on Apple devices: the date is stored
    at midnight UTC with no time zone, so it shows on the same day everywhere.
    """
    if all_day:
        day = due_date.date()
        return datetime(day.year, day.month, day.day, tzinfo=timezone.utc), None
    zone_name = time_zone or get_localzone_name()
    zone = _zone(zone_name)
    if due_date.tzinfo is None:
        return due_date.replace(tzinfo=zone), zone_name
    return due_date.astimezone(zone), zone_name


def _related(service, reminder: Reminder) -> ListRemindersResult | None:
    """The list's compound read result, for serialising the reminder's tags,
    alarms, attachments and repeat rule. Best-effort: a reminder whose list
    can't be re-read still serialises, with those fields empty."""
    try:
        return service.list_reminders(reminder.list_id, include_completed=True)
    except Exception:  # enrichment must not fail a write that already happened
        return None


def _parse_early_reminder(text: str) -> EarlyReminder:
    match = _EARLY_REMINDER_PATTERN.match(text or "")
    if not match:
        raise ToolError(
            f"Early reminder '{text}' isn't a whole number of hours or days — "
            "use values like '6 hours', '1 day' or '2 days'."
        )
    count = int(match.group(1))
    if count < 1:
        raise ToolError(f"Early reminder '{text}' must be at least 1 hour or day.")
    unit = (
        EarlyReminderUnit.HOURS
        if match.group(2).lower().startswith("hour")
        else EarlyReminderUnit.DAYS
    )
    return EarlyReminder(count=-count, unit=unit)


def _location_trigger(
        title: str | None, address: str | None, latitude: float | None,
        longitude: float | None, radius: float, proximity: str,
) -> dict | None:
    """The add_location_trigger() kwargs, or None when no location alert was asked for."""
    if latitude is None and longitude is None:
        return None
    if latitude is None or longitude is None:
        raise ToolError(
            "Give location_latitude and location_longitude together — the API "
            "cannot geocode location_address on its own."
        )
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ToolError(
            f"Location ({latitude}, {longitude}) is out of range: latitude is "
            "-90..90, longitude -180..180."
        )
    return {
        "title": title or "",
        "address": address or "",
        "latitude": latitude,
        "longitude": longitude,
        "radius": radius,
        "proximity": Proximity.ARRIVING if proximity == "arriving" else Proximity.LEAVING,
    }


def _urgent_enabled(reminder: Reminder) -> bool:
    return bool(reminder.urgent and reminder.urgent.enabled)


def _urgent_person_id(service, reminder: Reminder | None) -> str | None:
    """The per-account id an Urgent write needs, if any reminder reveals one.

    iCloud only exposes it on a reminder the Reminders app itself marked
    Urgent — so scan the user's reminders for one of those."""
    if reminder is not None and reminder.urgent and reminder.urgent.person_id:
        return reminder.urgent.person_id
    for other in service.reminders():
        if other.urgent and other.urgent.person_id:
            return other.urgent.person_id
    return None


def _clean_tag(name: str) -> str:
    return name.strip().lstrip("#").strip()


def _tag_changes(service, reminder: Reminder, add_tags, remove_tags):
    """Resolve tag additions/removals to (names to create, hashtags to delete).

    Runs before any write so a bad name fails the whole call cleanly."""
    add_tags = [clean for name in (add_tags or []) if (clean := _clean_tag(name))]
    remove_tags = [clean for name in (remove_tags or []) if (clean := _clean_tag(name))]
    if not add_tags and not remove_tags:
        return [], []
    attached = service.tags_for(reminder)
    to_delete = []
    for name in remove_tags:
        match = next(
            (h for h in attached if h.name.lower() == name.lower()), None
        )
        if match is None:
            current = ", ".join(sorted(h.name for h in attached)) or "none"
            raise ToolError(
                f"Tag '{name}' is not on this reminder — its tags are: {current}."
            )
        to_delete.append(match)
    removing = {id(h) for h in to_delete}
    remaining = {h.name.lower() for h in attached if id(h) not in removing}
    to_add = []
    for name in add_tags:
        if name.lower() in remaining:
            continue  # already on the reminder, or just re-added
        remaining.add(name.lower())
        to_add.append(name)
    return to_add, to_delete


def _apply_extras(
        service, reminder: Reminder, *, alerts, urgent_person_id, urgent,
        location, tag_adds, tag_dels, on_failure: str,
) -> None:
    """The per-reminder child writes shared by add_reminder and update_reminder."""
    try:
        if alerts is not None:
            service.set_early_reminders(reminder, alerts)
        if urgent_person_id is not None:
            service.set_urgent(reminder, urgent, person_id=urgent_person_id)
        if location is not None:
            service.add_location_trigger(reminder, **location)
        for hashtag in tag_dels:
            service.delete_hashtag(reminder, hashtag)
        for name in tag_adds:
            service.create_hashtag(reminder, name)
    except Exception as error:
        raise ToolError(f"{on_failure}: {error}")


def get_reminder_lists() -> list[RemindersListDict]:
    """List the user's Apple Reminders lists.

    Returns each list's id, title, and how many of its reminders are outstanding
    (not yet completed) and completed. Folders that group lists, and deleted lists,
    are left out. Use a list's id with get_reminders and add_reminder.
    """
    api = login()
    result = []
    for lst in api.reminders.lists():
        if lst.deleted or lst.is_group:
            continue
        outstanding = completed = 0
        for r in api.reminders.list_reminders(lst, include_completed=True).reminders:
            if r.deleted:
                continue
            if r.completed:
                completed += 1
            else:
                outstanding += 1
        result.append(
            {"id": lst.id, "title": lst.title, "outstanding": outstanding, "completed": completed}
        )
    return result


def get_reminders(
        list_id: ListId,
        include_completed: Annotated[bool, Field(
            description="True to include reminders that are already completed. Defaults to outstanding ones only.",
        )] = False,
) -> list[ReminderDict]:
    """List the reminders in one Apple Reminders list.

    Returns each reminder's title, notes, due date (ISO 8601 with UTC offset, or
    null), all_day, completed, flagged, priority (0 none, 1 high, 5 medium, 9 low),
    list_id, parent (the parent reminder's id for a subtask, else null) and id,
    plus its tags (names, without '#'), early_reminders (early alerts as strings
    like '6 hours' or '1 day'), urgent, alarms (location or date alerts),
    attachments (URLs or images) and recurrence (repeat rules; count 0 means it
    repeats forever). Fails if no list has that id.
    """
    lst = _get_list(list_id)
    result = login().reminders.list_reminders(lst, include_completed=include_completed)
    return [reminder_to_dict(r, result) for r in result.reminders if not r.deleted]


def add_reminder(
        list_id: ListId,
        title: Annotated[str, Field(description="The reminder's title.")],
        notes: Annotated[str, Field(description="Notes for the reminder body. Empty for none.")] = "",
        due_date: DueDate = None,
        all_day: AllDay = False,
        time_zone: TimeZone = None,
        priority: Priority = 0,
        flagged: Annotated[bool, Field(description="True to flag the reminder.")] = False,
        parent_reminder_id: Annotated[str | None, Field(
            description=(
                "To add this as a subtask, the id of the parent reminder, which must be "
                "in the same list. Null for an ordinary reminder."
            ),
        )] = None,
        tags: Annotated[list[str] | None, Field(
            description=(
                "Tag names to attach, without the '#', such as ['errand', 'home']. "
                "Tags in Reminders belong to the one reminder they're attached to; "
                "there is no shared list of tag categories to create first."
            ),
        )] = None,
        early_reminders: EarlyReminders = None,
        urgent: Urgent = None,
        location_title: LocationTitle = None,
        location_address: LocationAddress = None,
        location_latitude: LocationLatitude = None,
        location_longitude: LocationLongitude = None,
        location_radius: LocationRadius = 100.0,
        location_proximity: LocationProximity = "arriving",
) -> ReminderDict:
    """Add a new reminder to one Apple Reminders list.

    Only list_id and title are required; leave due_date null for a reminder with no
    due date. Tags, early_reminders, urgent and a location alert can all be set in
    this same call — early_reminders need a due date, and a location alert needs
    location_latitude and location_longitude together (the API can't geocode an
    address, and location alerts can't be removed later). This writes to the
    user's real reminders, so confirm the details with them first if anything is
    unclear. Returns the new reminder's details, including its id. Fails if no
    list has that id.
    """
    api = login()
    service = api.reminders
    lst = _get_list(list_id)
    if parent_reminder_id is not None and _get_reminder(parent_reminder_id, lst).list_id != lst.id:
        raise ToolError(f"Reminder '{parent_reminder_id}' is not in list '{list_id}'.")

    # Validate everything before the write so a bad option creates nothing.
    alerts = (
        None if early_reminders is None
        else [_parse_early_reminder(text) for text in early_reminders]
    )
    if alerts and due_date is None:
        raise ToolError("Early reminders fire before the due date — pass due_date too.")
    location = _location_trigger(
        location_title, location_address, location_latitude,
        location_longitude, location_radius, location_proximity,
    )
    urgent_person_id = None
    if urgent:
        urgent_person_id = _urgent_person_id(service, None)
        if urgent_person_id is None:
            raise ToolError(
                "The Urgent alert can't be set from here: iCloud only reveals the "
                "account id it needs on a reminder the Reminders app itself marked "
                "Urgent, and none was found. Mark one reminder Urgent in the "
                "Reminders app first, or leave urgent unset."
            )
    tag_adds = [clean for name in (tags or []) if (clean := _clean_tag(name))]

    zone_name = None
    if due_date is not None:
        due_date, zone_name = _due_fields(due_date, all_day, time_zone)

    reminder = service.create(
        lst,
        title=title,
        desc=notes,
        due_date=due_date,
        priority=priority,
        flagged=flagged,
        all_day=all_day and due_date is not None,
        time_zone=zone_name,
        parent_reminder_id=parent_reminder_id,
    )
    _apply_extras(
        service, reminder, alerts=alerts, urgent_person_id=urgent_person_id,
        urgent=True, location=location, tag_adds=tag_adds, tag_dels=[],
        on_failure="The reminder was created, but setting the rest failed",
    )
    return reminder_to_dict(reminder, _related(service, reminder))


def update_reminder(
        reminder_id: ReminderId,
        title: Annotated[str | None, Field(
            description="New title. Pass null to leave it unchanged.",
        )] = None,
        notes: Annotated[str | None, Field(
            description="New notes. Pass an empty string to remove them, null to leave them unchanged.",
        )] = None,
        due_date: Annotated[datetime | None, Field(
            description=(
                "New due date-time in ISO 8601, such as '2026-12-10T09:00:00'. A time without a "
                "UTC offset is read in time_zone. Pass null to leave it unchanged."
            ),
        )] = None,
        all_day: Annotated[bool | None, Field(
            description=(
                "True for a due day with no time, false for a due date-time. "
                "Pass null to leave it unchanged."
            ),
        )] = None,
        time_zone: TimeZone = None,
        clear_due_date: Annotated[bool, Field(
            description="True to remove the due date entirely; due_date is then ignored.",
        )] = False,
        completed: Annotated[bool | None, Field(
            description="True to tick the reminder off, false to reopen it. Pass null to leave it unchanged.",
        )] = None,
        priority: Annotated[Literal[0, 1, 5, 9] | None, Field(
            description="0 none, 1 high, 5 medium, 9 low. Pass null to leave it unchanged.",
        )] = None,
        flagged: Annotated[bool | None, Field(
            description="True to flag, false to unflag. Pass null to leave it unchanged.",
        )] = None,
        add_tags: Annotated[list[str] | None, Field(
            description=(
                "Tag names to attach, without the '#'. Tags belong to this reminder "
                "only. Pass null to leave the tags unchanged."
            ),
        )] = None,
        remove_tags: Annotated[list[str] | None, Field(
            description=(
                "Tag names to detach from this reminder. Each must already be on it — "
                "see its 'tags' field. Pass null to leave the tags unchanged."
            ),
        )] = None,
        early_reminders: EarlyReminders = None,
        urgent: Urgent = None,
        location_title: LocationTitle = None,
        location_address: LocationAddress = None,
        location_latitude: LocationLatitude = None,
        location_longitude: LocationLongitude = None,
        location_radius: LocationRadius = 100.0,
        location_proximity: LocationProximity = "arriving",
) -> ReminderDict:
    """Change an existing Apple reminder — several aspects at once.

    Get the reminder's id from get_reminders, or reuse the id add_reminder returned,
    then pass only the fields to change: every parameter left null keeps its current
    value. add_tags/remove_tags attach and detach tags; early_reminders replaces
    the early alerts ([] removes them all); urgent toggles the iOS Urgent alert;
    the location_* fields add a location alert, which can't be removed afterwards
    through these tools. This tool cannot move a reminder to another list. This
    writes to the user's real reminders, so confirm the changes with them first if
    anything is unclear. Returns the saved reminder's details. Fails if no
    reminder has that id.
    """
    api = login()
    service = api.reminders
    r = _get_reminder(reminder_id)
    changed = False  # a base field was touched and needs reminders.update(r)

    if title is not None:
        r.title = title
        changed = True
    if notes is not None:
        r.desc = notes
        changed = True
    if priority is not None:
        r.priority = priority
        changed = True
    if flagged is not None:
        r.flagged = flagged
        changed = True
    if completed is not None and completed != r.completed:
        r.completed = completed
        r.completed_date = None  # pyicloud stamps the current time when completing
        changed = True

    if clear_due_date:
        if r.due_date is not None or r.all_day or r.time_zone:
            changed = True
        r.due_date, r.time_zone, r.all_day = None, None, False
    else:
        new_all_day = r.all_day if all_day is None else all_day
        new_due = due_date
        if new_due is None and r.due_date is not None and (
            new_all_day != r.all_day or time_zone is not None
        ):
            # Switching an existing due date between all-day and timed: keep its
            # local day. Re-zoning a timed due date keeps the same instant.
            zone = _zone(time_zone or r.time_zone or get_localzone_name())
            new_due = r.due_date if r.all_day else r.due_date.astimezone(zone)
            new_due = new_due.replace(tzinfo=None)
        if new_due is not None:
            r.due_date, r.time_zone = _due_fields(new_due, new_all_day, time_zone or r.time_zone)
            r.all_day = new_all_day
            changed = True

    # Validate the extras before any write so a bad option changes nothing.
    alerts = (
        None if early_reminders is None
        else [_parse_early_reminder(text) for text in early_reminders]
    )
    if alerts and r.due_date is None:
        raise ToolError(
            "Early reminders fire before the due date — set due_date in the same "
            "call, or on the reminder first."
        )
    location = _location_trigger(
        location_title, location_address, location_latitude,
        location_longitude, location_radius, location_proximity,
    )
    urgent_person_id = None
    if urgent is not None and urgent != _urgent_enabled(r):
        urgent_person_id = _urgent_person_id(service, r)
        if urgent_person_id is None:
            raise ToolError(
                "The Urgent alert can't be set from here: iCloud only reveals the "
                "account id it needs on a reminder the Reminders app itself marked "
                "Urgent, and none was found. Mark one reminder Urgent in the "
                "Reminders app first, or leave urgent unset."
            )
    tag_adds, tag_dels = _tag_changes(service, r, add_tags, remove_tags)

    if changed:
        service.update(r)
    _apply_extras(
        service, r, alerts=alerts, urgent_person_id=urgent_person_id,
        urgent=bool(urgent), location=location, tag_adds=tag_adds,
        tag_dels=tag_dels,
        on_failure="The reminder's details were saved, but the rest failed",
    )
    return reminder_to_dict(r, _related(service, r))


def set_reminder_recurrence(
        reminder_id: ReminderId,
        frequency: Annotated[Literal["daily", "weekly", "monthly", "yearly"] | None, Field(
            description=(
                "How often the reminder repeats. Required to start a reminder repeating; "
                "pass null to keep the current frequency while changing interval or count."
            ),
        )] = None,
        interval: Annotated[int | None, Field(
            description=(
                "Repeat every N frequency units — 2 with 'weekly' is every other week. "
                "Pass null to keep the current interval; new rules default to every 1."
            ),
        )] = None,
        count: Annotated[int | None, Field(
            description=(
                "Stop repeating after this many occurrences. Pass null to keep the "
                "current count; a new rule with count null or 0 repeats forever."
            ),
        )] = None,
        clear: Annotated[bool, Field(
            description=(
                "True to remove the repeat rule entirely, so the reminder stops "
                "repeating. The other options are ignored then."
            ),
        )] = False,
) -> ReminderDict:
    """Set, change or remove a reminder's repeat rule — one tool for all three.

    Get the reminder's id from get_reminders. To make a plain reminder repeat,
    pass frequency ('daily', 'weekly', 'monthly' or 'yearly') plus an optional
    interval and count. To change a repeating reminder, pass only what should
    change. To stop it repeating, pass clear. This writes to the user's real
    reminders, so confirm the details with them first if anything is unclear.
    Returns the reminder's details, with the rule in its 'recurrence' field.
    Fails if no reminder has that id.
    """
    api = login()
    service = api.reminders
    r = _get_reminder(reminder_id)
    rules = service.recurrence_rules_for(r)

    if clear:
        for rule in rules:
            try:
                service.delete_recurrence_rule(r, rule)
            except Exception as error:
                raise ToolError(f"Could not remove the repeat rule: {error}")
        return reminder_to_dict(r, _related(service, r))

    if interval is not None and interval < 1:
        raise ToolError("interval must be at least 1.")
    if count is not None and count < 0:
        raise ToolError("count must be 0 (repeat forever) or more.")
    freq = _FREQUENCIES[frequency] if frequency is not None else None

    if rules:
        if freq is None and interval is None and count is None:
            raise ToolError(
                "Nothing to change — pass frequency, interval or count, or set "
                "clear to true to stop the reminder repeating."
            )
        try:
            service.update_recurrence_rule(
                rules[0], frequency=freq, interval=interval, occurrence_count=count,
            )
        except Exception as error:
            raise ToolError(f"Could not update the repeat rule: {error}")
        for extra in rules[1:]:  # a reminder carries at most one rule in practice
            try:
                service.delete_recurrence_rule(r, extra)
            except Exception:
                pass
    else:
        if freq is None:
            raise ToolError(
                f"Reminder '{reminder_id}' doesn't repeat yet — pass a frequency: "
                "'daily', 'weekly', 'monthly' or 'yearly'."
            )
        try:
            service.create_recurrence_rule(
                r, frequency=freq, interval=interval or 1,
                occurrence_count=count or 0,
            )
        except Exception as error:
            raise ToolError(f"Could not set the repeat rule: {error}")
    return reminder_to_dict(r, _related(service, r))


def add_reminder_attachment(
        reminder_id: ReminderId,
        url: Annotated[str, Field(
            description="A full URL starting with a scheme, such as 'https://example.com/page'.",
        )],
) -> ReminderDict:
    """Attach a URL to an Apple reminder — the link shown under it in the app.

    Get the reminder's id from get_reminders. This writes to the user's real
    reminders, so confirm the details with them first if anything is unclear.
    Returns the reminder's details; the new attachment's id is in its
    'attachments' field. Fails if no reminder has that id.
    """
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url.strip()):
        raise ToolError(f"'{url}' isn't a full URL — include a scheme, such as https://.")
    api = login()
    service = api.reminders
    r = _get_reminder(reminder_id)
    try:
        service.create_url_attachment(r, url.strip())
    except Exception as error:
        raise ToolError(f"Could not attach the URL: {error}")
    return reminder_to_dict(r, _related(service, r))


def remove_reminder_attachment(
        reminder_id: ReminderId,
        attachment_id: Annotated[str, Field(
            description=(
                "ID of the attachment to remove, from the 'attachments' field of "
                "get_reminders or add_reminder_attachment."
            ),
        )],
) -> ReminderDict:
    """Remove an attachment (a URL or image) from an Apple reminder.

    Get both ids from the reminder's 'attachments' field in get_reminders. This
    writes to the user's real reminders, so confirm which attachment to remove
    first. Returns the reminder's details. Fails if no reminder has that id, or
    the attachment isn't on it.
    """
    api = login()
    service = api.reminders
    r = _get_reminder(reminder_id)
    attached = service.attachments_for(r)
    match = next(
        (a for a in attached if a.id.rsplit("/", 1)[-1] == attachment_id.rsplit("/", 1)[-1]),
        None,
    )
    if match is None:
        raise ToolError(
            f"Attachment '{attachment_id}' isn't on this reminder — check its "
            "'attachments' field for the ids."
        )
    try:
        service.delete_attachment(r, match)
    except Exception as error:
        raise ToolError(f"Could not remove the attachment: {error}")
    return reminder_to_dict(r, _related(service, r))


def delete_reminder(reminder_id: ReminderId) -> ReminderDict:
    """Delete an Apple reminder.

    Get the reminder's id from get_reminders, or reuse the id add_reminder returned.
    Its subtasks are deleted with it, as in the Reminders app. Deleted reminders move
    to Recently Deleted in the Reminders app, where the user can restore them for a
    limited time. Always confirm with the user which reminder to delete before calling
    this. Returns the deleted reminder's details. Fails if no reminder has that id.
    """
    api = login()
    r = _get_reminder(reminder_id)
    deleted = reminder_to_dict(r, _related(api.reminders, r))

    lst = find_list_by_id(r.list_id)
    if lst is not None and not lst.deleted:
        for child in api.reminders.list_reminders(lst, include_completed=True).reminders:
            if child.parent_reminder_id == r.id and not child.deleted:
                api.reminders.delete(child)
    api.reminders.delete(r)
    return deleted


TOOLS = (
    get_reminder_lists,
    get_reminders,
    add_reminder,
    update_reminder,
    set_reminder_recurrence,
    add_reminder_attachment,
    remove_reminder_attachment,
    delete_reminder,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
