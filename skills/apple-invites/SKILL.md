---
name: apple-invites
description: Use when you need to access the user's Apple Invites — event invitations they host or were invited to — to read events and guest responses, preview or accept an invite link, RSVP, or create, publish, share or cancel an invite event. Calls the icloud-assistant MCP server, which reads and writes the user's iCloud Invites.
---
# Work with the user's Apple Invites with the `icloud-assistant` tools

This skill reads and writes the user's Apple Invites (iCloud event
invitations) through the invite tools of the `icloud-assistant`
MCP server. The tools' listed names may have a prefix, such as the server
or plugin name; use whichever names your tool list shows.

| Tool | Use it to |
|---|---|
| `get_invite_events` | List the user's invite events — ones they host and ones they were invited to. |
| `get_invite_event` | Read one event's details, invite link and guest responses by its ID. |
| `preview_invite_link` | Look at an invite link (host, your status) without joining it. |
| `accept_invite_link` | Actually accept an invite link and join the event. |
| `rsvp_invite` | Send or change the user's response — going, maybe, not going. |
| `create_invite_event` | Create a new invite event as an unpublished draft. |
| `publish_invite_event` | Publish a draft so guests can see it and links work. |
| `create_invite_link` | Make a one-time shareable invite link for a guest. |
| `cancel_invite_event` | Cancel an event the user hosts (guests see it withdrawn). |

## When to use it

- The user asks about their invites, who's coming to an event, or whether
  they've responded to one.
- The user received an `icloud.com/invites/…` link and wants to see what it
  is, accept it, or reply to it.
- The user asks you to create, publish, share or cancel an invite event.
- The user invokes this skill directly with `$apple-invites`.

Apple Invites is not the calendar: invite events don't appear in the user's
calendar, and calendar events can't be invited to from here. For the user's
schedule, use the calendar tools instead.

## Reading invite events

1. **List events** with `get_invite_events`. Each has an `id` other tools
   need, a `scope` (`private` means the user hosts it, `shared` means they
   were invited), a `status` (`draft`, `published` or `cancelled`), title,
   times and place. This list doesn't include guests or links.
2. **Open one event** with `get_invite_event` for its `invite_url`, the
   `participants` list (everyone on the invite, host included) and `guests`
   (each guest's RSVP: name, `status` — `going`, `maybe`, `not_going` or
   `no_response` — message and plus-ones).

## Invite links someone sent the user

1. **Preview first** with `preview_invite_link` — it shows the host, the
   event's id and the user's status without joining anything.
2. **To accept**, call `accept_invite_link` once the user says so. It really
   joins the event — the host can see it. Set the attendance response with
   `rsvp_invite` on the returned event's `id`.

## Creating and sharing an invite

1. **Collect the details**: title, `start`, `end` (or `open_ended` /
   `all_day`), venue (`location`, `address`, `city`), `description` and any
   guest caps. Times are ISO 8601 with a UTC offset.
2. **Call `create_invite_event` once** — the event is a draft guests can't
   see yet. Don't call it again to "retry" after a success.
3. **Call `publish_invite_event`** on the new `id` to make it live.
4. **Share it**: `create_invite_link` makes a one-time link for a guest —
   it needs at least one email or phone number and returns a sensitive `url`
   meant for that guest alone. For the general share link, read `invite_url`
   from `get_invite_event` after publishing.

Every write touches the user's real iCloud account and may notify guests, so
confirm the details with them first.

## Cancelling

`cancel_invite_event` marks an event cancelled — guests see it as withdrawn
and Apple may notify them. Always confirm which event first. It's a
reversible flag, not deletion: the host can reinstate it in the Invites app.

## If a tool fails or isn't available

- **`Invite event not found`**: call `get_invite_events` and retry with the
  exact `id` from the list.
- **A sign-in or two-factor error**: the tools can't ask for a password or
  2FA code. Pass the message on: the user needs to run
  `icloud-assistant-signin` (or `python -m icloud_assistant.icloud` from the
  plugin folder) in a terminal, which saves a trusted session the tools then
  reuse. Calendar, reminder, note and invite tools share the same session.
- **Rate limiting**: wait the number of seconds the message gives and retry.
- **"Can't create or edit"**: Apple gates event editing behind a
  subscription feature; tell the user their account can't do it here.
- **Anything else**: pass the error message on as-is. Never invent invite
  details or say a guest responded when a call failed.

## Examples

User: did everyone reply to my dinner invite?
→ `get_invite_events` → `get_invite_event` on the dinner's `id` → report each
guest's `status` from `guests`.

User: here's an invite link, accept it and say I'm going
→ `preview_invite_link` to check what it is → `accept_invite_link` →
`rsvp_invite` with the returned `id` and `status` `going`.
