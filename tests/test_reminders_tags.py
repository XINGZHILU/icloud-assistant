"""Reminder tags, alerts, recurrence and attachments, through a fake iCloud.

`reminders` here shadows the conftest fixture with an extended FakeReminders
that also mimics pyicloud's hashtag/alarm/attachment/recurrence operations.
"""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pyicloud.services.reminders.models import (
    Alarm,
    EarlyReminderUnit,
    Hashtag,
    LocationTrigger,
    Proximity,
    RecurrenceFrequency,
    RecurrenceRule,
    UrgentPresentationAlarms,
    URLAttachment,
)

import icloud_assistant.reminders.reminder_lists as reminder_lists
import icloud_assistant.reminders.tools as reminder_tools
from conftest import FakeReminders as _BaseFakeReminders, ToolCallError

pytestmark = pytest.mark.anyio


def _raw(record_id: str) -> str:
    return record_id.rsplit("/", 1)[-1]


class FakeReminders(_BaseFakeReminders):
    """Adds pyicloud's per-reminder child operations to the conftest fake."""

    def __init__(self):
        super().__init__()
        self.hashtags = {}
        self.attachments = {}
        self.recurrence_rules = {}
        self.alarms = {}
        self.triggers = {}
        self.urgent_calls = []

    def list_reminders(self, lst, include_completed=False, results_limit=200):
        result = super().list_reminders(lst, include_completed, results_limit)
        result.hashtags = dict(self.hashtags)
        result.attachments = dict(self.attachments)
        result.recurrence_rules = dict(self.recurrence_rules)
        result.alarms = dict(self.alarms)
        result.triggers = dict(self.triggers)
        return result

    def reminders(self, list_id=None):
        return iter(list(self.store.values()))

    # --- hashtags -----------------------------------------------------------

    def tags_for(self, reminder):
        return [h for h in self.hashtags.values() if h.reminder_id == reminder.id]

    def create_hashtag(self, reminder, name):
        tag = Hashtag(
            id=f"Hashtag/{uuid4().hex.upper()}", name=name, reminder_id=reminder.id
        )
        self.hashtags[tag.id] = tag
        reminder.hashtag_ids = [*reminder.hashtag_ids, _raw(tag.id)]
        return tag

    def delete_hashtag(self, reminder, hashtag):
        self.hashtags.pop(hashtag.id, None)
        reminder.hashtag_ids = [
            i for i in reminder.hashtag_ids if i != _raw(hashtag.id)
        ]

    # --- alerts -------------------------------------------------------------

    def set_early_reminders(self, reminder, alerts):
        reminder.early_reminders = tuple(alerts)

    def set_urgent(self, reminder, enabled, *, person_id=None):
        self.urgent_calls.append((reminder.id, enabled, person_id))
        reminder.urgent = UrgentPresentationAlarms(enabled=enabled, person_id=person_id)

    def add_location_trigger(self, reminder, title="", address="", latitude=0.0,
                             longitude=0.0, radius=100.0, proximity=Proximity.ARRIVING):
        alarm = Alarm(
            id=f"Alarm/{uuid4().hex.upper()}", alarm_uid="",
            reminder_id=reminder.id, trigger_id="",
        )
        trigger = LocationTrigger(
            id=f"AlarmTrigger/{uuid4().hex.upper()}", alarm_id=alarm.id,
            title=title, address=address, latitude=latitude, longitude=longitude,
            radius=radius, proximity=proximity,
        )
        alarm.trigger_id = _raw(trigger.id)
        self.alarms[alarm.id] = alarm
        self.triggers[trigger.id] = trigger
        reminder.alarm_ids = [*reminder.alarm_ids, _raw(alarm.id)]
        return alarm, trigger

    # --- recurrence ---------------------------------------------------------

    def recurrence_rules_for(self, reminder):
        return [
            r for r in self.recurrence_rules.values() if r.reminder_id == reminder.id
        ]

    def create_recurrence_rule(self, reminder, *, frequency=RecurrenceFrequency.DAILY,
                               interval=1, occurrence_count=0, first_day_of_week=0):
        rule = RecurrenceRule(
            id=f"RecurrenceRule/{uuid4().hex.upper()}", reminder_id=reminder.id,
            frequency=frequency, interval=interval,
            occurrence_count=occurrence_count, first_day_of_week=first_day_of_week,
        )
        self.recurrence_rules[rule.id] = rule
        reminder.recurrence_rule_ids = [*reminder.recurrence_rule_ids, _raw(rule.id)]
        return rule

    def update_recurrence_rule(self, rule, *, frequency=None, interval=None,
                               occurrence_count=None, first_day_of_week=None):
        if frequency is not None:
            rule.frequency = frequency
        if interval is not None:
            rule.interval = interval
        if occurrence_count is not None:
            rule.occurrence_count = occurrence_count
        if first_day_of_week is not None:
            rule.first_day_of_week = first_day_of_week

    def delete_recurrence_rule(self, reminder, rule):
        self.recurrence_rules.pop(rule.id, None)
        reminder.recurrence_rule_ids = [
            i for i in reminder.recurrence_rule_ids if i != _raw(rule.id)
        ]

    # --- attachments --------------------------------------------------------

    def attachments_for(self, reminder):
        return [a for a in self.attachments.values() if a.reminder_id == reminder.id]

    def create_url_attachment(self, reminder, url, uti="public.url"):
        attachment = URLAttachment(
            id=f"Attachment/{uuid4().hex.upper()}",
            reminder_id=reminder.id, url=url, uti=uti,
        )
        self.attachments[attachment.id] = attachment
        reminder.attachment_ids = [*reminder.attachment_ids, _raw(attachment.id)]
        return attachment

    def delete_attachment(self, reminder, attachment):
        self.attachments.pop(attachment.id, None)
        reminder.attachment_ids = [
            i for i in reminder.attachment_ids if i != _raw(attachment.id)
        ]


@pytest.fixture
def reminders(monkeypatch) -> FakeReminders:
    """The extended fake, wired in wherever the tools call login()."""
    fake = FakeReminders()
    api = SimpleNamespace(reminders=fake)
    monkeypatch.setattr(reminder_tools, "login", lambda: api)
    monkeypatch.setattr(reminder_lists, "login", lambda: api)
    return fake


# --- tags --------------------------------------------------------------------

async def test_add_reminder_with_tags(call, reminders):
    added = await call("add_reminder", list_id="List/job", title="Send CV",
                       tags=["errand", "#home"])

    assert added["tags"] == ["errand", "home"]
    stored = reminders.store[added["id"]]
    assert sorted(h.name for h in reminders.tags_for(stored)) == ["errand", "home"]


async def test_update_add_and_remove_tags(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    tagged = await call("update_reminder", reminder_id=r.id, add_tags=["work", "blue"])
    assert tagged["tags"] == ["work", "blue"]

    updated = await call("update_reminder", reminder_id=r.id,
                         add_tags=["home"], remove_tags=["work"])
    assert updated["tags"] == ["blue", "home"]
    assert [h.name for h in reminders.tags_for(reminders.store[r.id])] == ["blue", "home"]


async def test_update_tags_only_does_not_rewrite_the_reminder(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    await call("update_reminder", reminder_id=r.id, add_tags=["work"])

    assert reminders.updated == []


async def test_remove_tag_that_isnt_there_fails(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")
    await call("update_reminder", reminder_id=r.id, add_tags=["work"])

    with pytest.raises(ToolCallError, match="its tags are: work"):
        await call("update_reminder", reminder_id=r.id, remove_tags=["nope"])

    assert [h.name for h in reminders.tags_for(reminders.store[r.id])] == ["work"]


async def test_tags_show_up_in_get_reminders(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")
    reminders.create_hashtag(r, "work")

    [got] = await call("get_reminders", list_id="List/job")
    assert got["tags"] == ["work"]


# --- early reminders -----------------------------------------------------------

async def test_add_reminder_with_early_reminders(call, reminders):
    added = await call("add_reminder", list_id="List/job", title="Flight",
                       due_date="2026-12-10T09:00:00", time_zone="UTC",
                       early_reminders=["6 hours", "1 day"])

    stored = reminders.store[added["id"]]
    assert [(a.count, a.unit) for a in stored.early_reminders] == [
        (-6, EarlyReminderUnit.HOURS), (-1, EarlyReminderUnit.DAYS)]
    assert added["early_reminders"] == ["6 hours", "1 day"]


async def test_update_early_reminders_replace_and_clear(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    updated = await call("update_reminder", reminder_id=r.id,
                         due_date="2026-12-10T09:00:00", early_reminders=["2 days"])
    assert updated["early_reminders"] == ["2 days"]

    cleared = await call("update_reminder", reminder_id=r.id, early_reminders=[])
    assert cleared["early_reminders"] == []
    assert reminders.store[r.id].early_reminders == ()


async def test_early_reminders_need_a_due_date(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    with pytest.raises(ToolCallError, match="due date"):
        await call("add_reminder", list_id="List/job", title="No due",
                   early_reminders=["1 day"])
    with pytest.raises(ToolCallError, match="due date"):
        await call("update_reminder", reminder_id=r.id, early_reminders=["1 day"])
    assert reminders.store == {r.id: r}  # the failed add created nothing


async def test_early_reminder_text_is_validated(call, reminders):
    with pytest.raises(ToolCallError, match="hours or days"):
        await call("add_reminder", list_id="List/job", title="x",
                   due_date="2026-12-10T09:00:00", early_reminders=["soonish"])


# --- urgent --------------------------------------------------------------------

async def test_urgent_needs_a_person_id_from_the_reminders_app(call, reminders):
    with pytest.raises(ToolCallError, match="Reminders app"):
        await call("add_reminder", list_id="List/job", title="Pay now", urgent=True)
    assert reminders.store == {}


async def test_urgent_reuses_a_person_id_found_on_another_reminder(call, reminders):
    reminders.add(list_id="List/job", title="App made",
                  urgent=UrgentPresentationAlarms(enabled=True, person_id="person-1"))

    added = await call("add_reminder", list_id="List/job", title="Pay now", urgent=True)

    assert added["urgent"] is True
    assert reminders.urgent_calls == [(added["id"], True, "person-1")]

    updated = await call("update_reminder", reminder_id=added["id"], urgent=False)
    assert updated["urgent"] is False
    assert reminders.urgent_calls[-1] == (added["id"], False, "person-1")


async def test_urgent_false_on_a_plain_reminder_is_a_noop(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    updated = await call("update_reminder", reminder_id=r.id, urgent=False)

    assert updated["urgent"] is False
    assert reminders.urgent_calls == []


# --- location alerts -------------------------------------------------------------

async def test_add_reminder_with_a_location_alert(call, reminders):
    added = await call("add_reminder", list_id="List/job", title="Buy milk",
                       location_title="Tesco", location_address="1 High St",
                       location_latitude=51.5, location_longitude=-0.1,
                       location_radius=250, location_proximity="arriving")

    [alarm] = added["alarms"]
    assert alarm["kind"] == "location"
    assert alarm["title"] == "Tesco"
    assert alarm["address"] == "1 High St"
    assert alarm["latitude"] == 51.5 and alarm["longitude"] == -0.1
    assert alarm["radius"] == 250 and alarm["proximity"] == "arriving"


async def test_update_can_add_a_leaving_location_alert(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    updated = await call("update_reminder", reminder_id=r.id,
                         location_latitude=51.5, location_longitude=-0.1,
                         location_proximity="leaving")

    assert updated["alarms"][0]["proximity"] == "leaving"


@pytest.mark.parametrize("kwargs", [
    {"location_latitude": 51.5},
    {"location_longitude": -0.1},
])
async def test_location_needs_both_coordinates(call, reminders, kwargs):
    with pytest.raises(ToolCallError, match="together"):
        await call("add_reminder", list_id="List/job", title="x", **kwargs)
    assert reminders.store == {}


# --- recurrence -----------------------------------------------------------------

async def test_start_a_reminder_repeating(call, reminders):
    r = reminders.add(list_id="List/job", title="Water plants")

    updated = await call("set_reminder_recurrence", reminder_id=r.id,
                         frequency="weekly", interval=2, count=10)

    [rule] = updated["recurrence"]
    assert (rule["frequency"], rule["interval"], rule["count"]) == ("weekly", 2, 10)
    stored = next(iter(reminders.recurrence_rules.values()))
    assert stored.frequency == RecurrenceFrequency.WEEKLY


async def test_change_and_clear_an_existing_rule(call, reminders):
    r = reminders.add(list_id="List/job", title="Water plants")
    reminders.create_recurrence_rule(
        r, frequency=RecurrenceFrequency.DAILY, interval=3)

    updated = await call("set_reminder_recurrence", reminder_id=r.id, count=5)
    [rule] = updated["recurrence"]
    assert (rule["frequency"], rule["interval"], rule["count"]) == ("daily", 3, 5)

    cleared = await call("set_reminder_recurrence", reminder_id=r.id, clear=True)
    assert cleared["recurrence"] == []
    assert reminders.recurrence_rules == {}


async def test_recurrence_on_a_plain_reminder_needs_frequency(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    with pytest.raises(ToolCallError, match="frequency"):
        await call("set_reminder_recurrence", reminder_id=r.id, interval=2)


async def test_recurrence_nothing_to_change(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")
    reminders.create_recurrence_rule(r, frequency=RecurrenceFrequency.DAILY)

    with pytest.raises(ToolCallError, match="Nothing to change"):
        await call("set_reminder_recurrence", reminder_id=r.id)


# --- attachments ------------------------------------------------------------------

async def test_add_and_remove_a_url_attachment(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    updated = await call("add_reminder_attachment", reminder_id=r.id,
                         url="https://example.com/page")
    [attachment] = updated["attachments"]
    assert attachment["kind"] == "url"
    assert attachment["url"] == "https://example.com/page"

    removed = await call("remove_reminder_attachment", reminder_id=r.id,
                         attachment_id=attachment["id"])
    assert removed["attachments"] == []
    assert reminders.attachments == {}


async def test_attachment_url_needs_a_scheme(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    with pytest.raises(ToolCallError, match="scheme"):
        await call("add_reminder_attachment", reminder_id=r.id, url="example.com")


async def test_remove_attachment_that_isnt_there(call, reminders):
    r = reminders.add(list_id="List/job", title="Task")

    with pytest.raises(ToolCallError, match="isn't on this reminder"):
        await call("remove_reminder_attachment", reminder_id=r.id,
                   attachment_id="Attachment/nope")
