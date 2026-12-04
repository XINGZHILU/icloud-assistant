---
name: apple-reminders
description: Use when you need to access the user's Apple Reminders, either to read what's on them (tasks, to-dos, what's due, what to buy) or to add, complete, change or delete a reminder — including tags, early alerts, Urgent and location alerts, repeat rules and URL attachments. Calls the icloud-reminders MCP server, which reads and writes the user's iCloud reminders.
---
# Access the user's reminders with the `icloud-reminders` tools

This skill reads and writes the user's Apple Reminders through the reminder
tools of the `icloud-reminders` MCP server. The tools' listed names
may have a prefix, such as the server or plugin name; use whichever names your
tool list shows.

| Tool | Use it to |
|---|---|
| `get_reminder_lists` | List the IDs, names and outstanding/completed counts of the user's reminder lists. |
| `get_reminders` | Read the reminders in one list, with their tags, alerts, attachments and repeat rules. |
| `add_reminder` | Add a reminder — optionally a subtask — with tags, early alerts, an Urgent or location alert in the same call. |
| `update_reminder` | Change, complete or reopen a reminder by its ID, including adding/removing its tags and alerts. |
| `set_reminder_recurrence` | Make a reminder repeat, change its repeat rule, or stop it repeating. |
| `add_reminder_attachment` | Attach a URL to a reminder. |
| `remove_reminder_attachment` | Remove an attachment from a reminder by its ID. |
| `delete_reminder` | Delete a reminder and its subtasks by its ID. |

## When to use it

- The user asks what's on their to-do list, what they need to do, buy or
  remember, or what's due today or this week.
- The user asks you to remind them of something, add a task, tick something
  off, or remove a reminder — including "remind me a day before", "when I get
  to the office", "every week" or "tag it #errand".
- The user invokes this skill directly with `$apple-reminders`.

## Reading reminders

1. **Get the list IDs** with `get_reminder_lists`, unless you already have
   them from earlier in the conversation. Tools take the `id`, not the name.
   The counts tell you which lists have outstanding reminders.
2. **Read each list** the request could involve with `get_reminders`.
   Completed reminders are left out unless `include_completed` is true.
3. Each reminder's `due` is an ISO 8601 date-time with a UTC offset, or null.
   `all_day` true means a date with no particular time; report it as a day,
   not midnight. Convert times to the user's time zone when you reply.
4. **Subtasks** appear alongside other reminders: the `parent` field holds
   the parent reminder's id. Group them under their parent when replying.
   `priority` is 0 none, 1 high, 5 medium, 9 low; `flagged` is the flag.
5. **`tags`** holds the tag names on the reminder. **`early_reminders`** lists
   the early alerts ("6 hours", "1 day"). **`urgent`** is the iOS Urgent
   alert. **`alarms`** lists location and date alerts, **`attachments`** the
   URLs and images, **`recurrence`** the repeat rule (`count` 0 = forever).

## Adding a reminder

1. **Collect the details**: `title`, `notes`, `due_date`, `all_day`,
   `priority` (0/1/5/9), `flagged` and which list. For a subtask, also the
   `parent_reminder_id`, which must be a reminder in the same list.
2. **Choose the list.** Use the one the user named. Otherwise pick the
   obvious one from `get_reminder_lists` (for example Shopping for
   groceries), or ask in one short question if it isn't obvious. Pass its
   `id` as `list_id`.
3. **Due dates.** Pass `due_date` as an ISO 8601 date-time. A time with no
   UTC offset is read in `time_zone` (an IANA name such as
   `Europe/London`), or in the server's own zone if `time_zone` is null.
   For a whole-day reminder set `all_day` true — only the date part is used
   and it shows on that day on every device.
4. **Call `add_reminder` once** and tell the user what was created, using
   the details the tool returns.

`add_reminder` writes to the user's real reminders, which sync to all their
devices. Never add a reminder the user didn't ask for, and don't call it
again to "retry" after a success.

### Tags, alerts and extras — in the same call

- **Tags**: pass `tags` like `["errand", "home"]` (no '#'). Tags belong to
  the one reminder they're attached to — there's no shared tag list to
  create first. On `update_reminder`, use `add_tags` and `remove_tags`
  (a name in `remove_tags` must already be on the reminder).
- **Early alerts**: `early_reminders` takes strings like `"6 hours"`,
  `"1 day"` — whole hours or days only — and needs a `due_date`. On update,
  `[]` removes them all.
- **Urgent**: `urgent` toggles the iOS "Urgent" alert. It only works if some
  reminder has been marked Urgent in the Reminders app before — iCloud
  reveals the account id needed only there — so expect it to fail otherwise
  and tell the user.
- **Location alert**: pass `location_latitude` **and** `location_longitude`
  together, with optional `location_title`, `location_address`,
  `location_radius` (metres, default 100) and `location_proximity`
  (`"arriving"` or `"leaving"`). The address is display text — nothing is
  geocoded — so look up coordinates or ask the user. A location alert can't
  be removed through these tools afterwards.
- **Repeating**: use `set_reminder_recurrence` after creating the reminder.
- **Links**: use `add_reminder_attachment` to attach a URL.

## Repeating reminders

`set_reminder_recurrence` covers the whole repeat rule:

- `frequency` is `"daily"`, `"weekly"`, `"monthly"` or `"yearly"` —
  required to start a reminder repeating.
- `interval` is every N of those (`2` + `weekly` = every other week);
  `count` stops it after N occurrences (0 or null = forever).
- `clear: true` removes the rule entirely.

## Attachments

`add_reminder_attachment` attaches a full URL (`https://...`) to a reminder;
`remove_reminder_attachment` removes one by the `id` shown in the
reminder's `attachments` field. Image attachments can't be added here.

## Changing a reminder

1. **Find the reminder's ID** with `get_reminders`: the `id` field.
2. **Call `update_reminder` once** with the reminder ID and only the fields
   to change — details and tags/alerts can change in one call. Anything left
   as null keeps its current value; an empty `notes` clears the notes,
   `clear_due_date` removes the due date, and an empty `early_reminders`
   removes all early alerts.
3. Set `completed` true to tick the reminder off, or false to reopen it.
   A reminder can't be moved to another list — delete it and add it to the
   other list instead, telling the user first.

## Deleting a reminder

1. **Confirm with the user which reminder to delete.** Its subtasks are
   deleted with it.
2. **Call `delete_reminder` once** with the reminder ID. Deleted reminders
   move to Recently Deleted in the Reminders app, where the user can restore
   them for a limited time.

## If a tool fails or isn't available

- **`Reminders list '…' not found`**: call `get_reminder_lists` and retry
  with the exact `id` value from the list. If nothing matches, show the user
  the available lists.
- **`Reminder '…' not found`**: call `get_reminders` for the list it should
  be in and retry with the exact `id`.
- **`Tag '…' is not on this reminder`** or **`Attachment '…' isn't on this
  reminder`**: check the reminder's `tags`/`attachments` fields for what is
  actually there.
- **Urgent errors**: the account id needed is only visible on a reminder the
  Reminders app marked Urgent — ask the user to mark one in the app once.
- **`… is not set`**: a credential is missing. Pass the message on: it names
  the file, usually `~/.icloud-assistant/credentials.env`.
- **A sign-in or two-factor error**: the tools can't ask for a password or
  2FA code themselves. Pass the message on: the user needs to run
  `icloud-assistant-signin` (or `python -m
  icloud_assistant.icloud` from the plugin folder) in a
  terminal, which saves a trusted session the tools then reuse.
- **Anything else**, or the tools aren't in your tool list: tell the user
  that the `icloud-reminders` MCP server isn't working, and include
  the error message. Suggest they check that the server or plugin is enabled
  in their agent app and that the app's logs show `icloud-reminders`
  connecting.
- Never invent reminders or say a list is empty when a call failed.

## Examples

User: what's on my to-do list?
→ `get_reminder_lists` → `get_reminders` for each list with outstanding
reminders → reply grouped by list, subtasks under their parents, flagging
anything due soon.

User: remind me to buy milk on Friday, tagged #errand, and nudge me the day before
→ `get_reminder_lists` for the obvious list's `id` → `add_reminder` with
that `list_id`, `title` "Buy milk", `due_date` Friday `00:00`, `all_day`
true, `tags` `["errand"]` and `early_reminders` `["1 day"]` → confirm.

User: water the plants every other week
→ `get_reminder_lists` → `add_reminder` → `set_reminder_recurrence` with
`frequency` `"weekly"` and `interval` `2` → confirm.

User: remind me to take the bins out when I get home
→ `add_reminder` with `location_latitude`/`location_longitude` of home
(ask the user or look them up), `location_proximity` `"arriving"` → confirm.

User: tick off the dentist reminder
→ `get_reminder_lists` → `get_reminders` on the list that has it →
`update_reminder` with that reminder's `id` and `completed` true →
confirm it's done.
