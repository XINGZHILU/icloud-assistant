"""Apple Reminders tools: the user's iCloud reminder lists and reminders, through pyicloud."""
from datetime import datetime, timezone
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pyicloud.services.reminders import Reminder, RemindersList
from tzlocal import get_localzone_name

from icloud_assistant.app import mcp
from icloud_assistant.icloud import login
from icloud_assistant.apple_reminder.reminder_lists import RemindersListDict, find_list_by_id
from icloud_assistant.apple_reminder.reminders import ReminderDict, reminder_to_dict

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


@mcp.tool()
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


@mcp.tool()
def get_reminders(
        list_id: ListId,
        include_completed: Annotated[bool, Field(
            description="True to include reminders that are already completed. Defaults to outstanding ones only.",
        )] = False,
) -> list[ReminderDict]:
    """List the reminders in one Apple Reminders list.

    Returns each reminder's title, notes, due date (ISO 8601 with UTC offset, or
    null), all_day, completed, flagged, priority (0 none, 1 high, 5 medium, 9 low),
    list_id, parent (the parent reminder's id for a subtask, else null) and id.
    Fails if no list has that id.
    """
    lst = _get_list(list_id)
    result = login().reminders.list_reminders(lst, include_completed=include_completed)
    return [reminder_to_dict(r) for r in result.reminders if not r.deleted]


@mcp.tool()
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
) -> ReminderDict:
    """Add a new reminder to one Apple Reminders list.

    Only list_id and title are required; leave due_date null for a reminder with no
    due date. This writes to the user's real reminders, so confirm the details with
    them first if anything is unclear. Returns the new reminder's details, including
    its id. Fails if no list has that id.
    """
    lst = _get_list(list_id)
    if parent_reminder_id is not None and _get_reminder(parent_reminder_id, lst).list_id != lst.id:
        raise ToolError(f"Reminder '{parent_reminder_id}' is not in list '{list_id}'.")

    zone_name = None
    if due_date is not None:
        due_date, zone_name = _due_fields(due_date, all_day, time_zone)

    reminder = login().reminders.create(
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
    return reminder_to_dict(reminder)


@mcp.tool()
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
) -> ReminderDict:
    """Change an existing Apple reminder.

    Get the reminder's id from get_reminders, or reuse the id add_reminder returned,
    then pass only the fields to change: every parameter left null keeps its current
    value. This tool cannot move a reminder to another list. This writes to the user's
    real reminders, so confirm the changes with them first if anything is unclear.
    Returns the saved reminder's details. Fails if no reminder has that id.
    """
    r = _get_reminder(reminder_id)

    if title is not None:
        r.title = title
    if notes is not None:
        r.desc = notes
    if priority is not None:
        r.priority = priority
    if flagged is not None:
        r.flagged = flagged
    if completed is not None and completed != r.completed:
        r.completed = completed
        r.completed_date = None  # pyicloud stamps the current time when completing

    if clear_due_date:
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

    login().reminders.update(r)
    return reminder_to_dict(r)


@mcp.tool()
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
    deleted = reminder_to_dict(r)

    lst = find_list_by_id(r.list_id)
    if lst is not None and not lst.deleted:
        for child in api.reminders.list_reminders(lst, include_completed=True).reminders:
            if child.parent_reminder_id == r.id and not child.deleted:
                api.reminders.delete(child)
    api.reminders.delete(r)
    return deleted
