---
name: calendar-access
description: Use when you need to access the user's calendar, either to read what's on it (events, free time, what's next, this week's schedule) or to add, change or delete an event in it. Calls the icloud-assistant MCP server, which reads and writes the user's iCloud calendars.
---
# Access the user's calendar with the `icloud-assistant` tools

This skill reads and adds to the user's calendar through the calendar tools of
the `icloud-assistant` MCP server. The tools' listed names may have a prefix,
such as the server or plugin name; use whichever names your tool list shows.

| Tool | Use it to |
|---|---|
| `get_calendars` | List the IDs and names of the user's iCloud calendars. |
| `get_events` | Read events from one iCloud calendar between `start` and `end`. |
| `add_event` | Add a one-off or repeating event to one iCloud calendar. |
| `edit_event` | Change an existing event's details by its ID. |
| `delete_event` | Permanently delete an event by its ID. |

The user's schedule comes from their **iCloud calendars** (for example
Academic, Extracurricular and Calendar): `get_calendars`, then `get_events`
for each one.

Subscribed calendars and calendars from other accounts, such as Outlook or a
university Exchange account, aren't available. If the user asks about one,
say so.

## When to use it

- The user asks what's on their calendar, what's next, when they're free, or
  about a specific day, week or event.
- The user asks you to add, put or schedule something in their calendar.
- The user invokes this skill directly with `$calendar-access`.

## Times

- Pass every time as an ISO 8601 date-time **with a UTC offset**, such as
  `2026-12-01T09:00:00+00:00`. Use the user's local time zone, and work out
  relative dates ("tomorrow", "next Monday") from today's date before calling.
- `start` is inclusive and `end` is exclusive. For a whole day, go from that
  day's `00:00` to the next day's `00:00`. For "this week", go from Monday
  `00:00` to the following Monday `00:00`.
- Results show times in the event's own time zone. Convert them to the user's
  time zone when you reply.

## Reading the schedule

1. **Pick the period** from the user's request, as described under Times.
2. **Get the calendar IDs** with `get_calendars`, unless you already have
   them from earlier in the conversation. Tools take the `id`, not the name.
3. **Read each calendar.** Call `get_events` once per calendar ID. If the
   user names one calendar, only read that one.
4. **Merge and answer.** Combine the results in time order and leave out
   empty fields. Group them by day for periods longer than a day. An empty
   list means nothing is scheduled in that calendar for that period, not
   that the call failed.

To find free time, read every source for the period and report the gaps
between events.

## Adding an event

1. **Collect the details**: title (`summary`), `start`, `end`, `location`,
   `description` and which calendar. Pass an empty string for a location or
   description the user didn't give.
2. **Choose the calendar.** Use the one the user named. Otherwise pick the
   obvious one from `get_calendars` (for example Academic for a supervision),
   or ask in one short question if it isn't obvious. Pass its `id` as
   `calendar_id`.
3. **Ask only when needed.** If the date, time or length is unclear, ask
   before calling. Don't guess an end time unless the user gave a duration or
   the kind of event makes it obvious, and if you assume one, say so.
4. **Call `add_event` once** and tell the user what was created, using the
   details the tool returns.

`add_event` writes to the user's real calendar, which syncs to all their
devices. Never add an event the user didn't ask for, and don't call it again
to "retry" after a success.

For a repeating event, pass `recurrence` as an iCalendar RRULE value, such as
`FREQ=WEEKLY;BYDAY=MO,WE` or `FREQ=DAILY;COUNT=10`. Add `UNTIL` to stop
repeating on a date: `FREQ=WEEKLY;UNTIL=20261231T235959Z`.

`add_event` can't invite people or set alerts. If the user asks for one of
these, tell them it isn't supported and that they can do it in the Calendar
app.

## Editing an event

1. **Find the event's ID** with `get_events`: the `id` field on the event.
   For a repeating event, every occurrence shows the same ID — it refers to
   the whole series.
2. **Call `edit_event` once** with the calendar ID, the event ID and only the
   fields to change. Anything left as null keeps its current value; an empty
   string clears `location`, `description` or `recurrence`.
3. Changes apply to the whole event or series — it can't edit one occurrence
   of a repeating event alone.

## Deleting an event

1. **Confirm with the user which event to delete.** `delete_event` is
   permanent: deleted events cannot be restored.
2. **Find the event's ID** with `get_events`, then call `delete_event` once
   with the calendar ID and event ID. For a repeating event, the ID refers to
   the whole series and every occurrence is deleted — it can't delete one
   occurrence alone.

## If a tool fails or isn't available

- **`Calendar '…' not found`**: call `get_calendars` and retry with the exact
  `id` value from the list. If nothing matches, show the user the available
  calendars.
- **`… is not set`**: a credential is missing. Pass the message on: it names
  the file to add it to, usually `~/.icloud-assistant/credentials.env`.
- **A sign-in or two-factor error**: the tools can't ask for a password or
  2FA code themselves. Pass the message on: the user needs to run
  `icloud-assistant-signin` (or `python -m icloud_assistant.icloud` from the
  plugin folder) in a terminal, which saves a trusted session the tools then
  reuse. Calendar, reminder and note tools share the same session.
- **Anything else**, or the tools aren't in your tool list: tell the user that
  the `icloud-assistant` MCP server isn't working, and include the error
  message. Suggest they check that the server or plugin is enabled in their
  agent app, that `credentials.env` is set up as the project's README
  describes, and that the app's logs show `icloud-assistant` connecting.
- Never invent events or say a period is free when a call failed.

## Examples

User: what have I got tomorrow?
→ `get_calendars` → `get_events` for each calendar, all from tomorrow `00:00`
to the day after `00:00` → reply with the merged list in time order.

User: add a supervision on Thursday at 4pm for an hour in Academic
→ `get_calendars` for Academic's `id` → `add_event` with that `calendar_id`,
`summary` `Supervision`, `start` Thursday `16:00`, `end` Thursday `17:00`,
with the user's UTC offset, and an empty `location` and `description` →
confirm what was created.
