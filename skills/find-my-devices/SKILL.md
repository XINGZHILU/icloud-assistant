---
name: find-my-devices
description: Use when you need to find the user's Apple devices — see where they are, check their battery, make one play a sound, show a message on its screen, or lock a lost device in lost mode. Calls the icloud-assistant MCP server, which talks to the user's iCloud Find My.
---
# Find the user's Apple devices with the `icloud-assistant` tools

This skill locates and alerts the user's Apple devices through the Find My
tools of the `icloud-assistant` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool list
shows.

| Tool | Use it to |
|---|---|
| `get_devices` | List the user's devices with IDs, last-known locations, battery and supported actions. |
| `play_sound_on_device` | Make a device ring out loud so the user can find it. |
| `display_message_on_device` | Show a message on a device's screen, optionally with a sound. |
| `enable_lost_mode` | Lock a lost device and show a message and contact number on it. |

## When to use it

- The user asks where a device is, which devices they have, or a device's
  battery level.
- The user can't find a device nearby — play a sound on it.
- The user has lost a device and wants to show a message or lock it.
- The user invokes this skill directly with `$find-my-devices`.

## Reading locations and battery

1. **Call `get_devices`.** Every device comes back with an `id`, `name`,
   `model_name` (such as "iPhone 15"), `device_type`, battery fields, and the
   capability flags `location_available`, `sound_available`,
   `messaging_available` and `lost_mode_available`.
2. **Read `location`.** It holds `latitude`, `longitude`, the `timestamp` the
   position was recorded, and accuracy details — or null when the device can't
   be located. Positions are cached by iCloud, so always tell the user *when*
   the location was recorded, not just where.
3. **Only refresh when asked for "right now".** `get_devices` with
   `refresh=true` asks Apple's servers for fresh positions. It takes several
   seconds and shouldn't be spammed — use it when the user needs the current
   location, not for casual checks.

## Acting on a device

The actions below reach out to the physical device: they are **audible or
visible to whoever has it**, including a stranger who found it. Always confirm
with the user which device and what it should do before calling — never ring,
message or lock a device on a guess.

- **Lost nearby** (sofa, car, other room): `play_sound_on_device`. The device
  rings loudly for a couple of minutes even on silent.
- **Left somewhere or being picked up**: `display_message_on_device` puts text
  on its screen, for example a contact number. Set `play_sound=true` to make it
  ring too.
- **Actually lost**: `enable_lost_mode` locks the device, shows your message
  and a call button for `phone_number` on its lock screen, and starts Find My
  tracking. Only set `passcode` if the user asks — they will need it to unlock
  the device afterwards.

Each tool fails clearly when the device doesn't support the action — check the
capability flags from `get_devices` before promising the user it will work.

**Erasing a device is not available through these tools.** It is unrecoverable,
so only the user can do it — if they ask, point them to the Find My app or
icloud.com/find.

## If a tool fails or isn't available

- **`Device '…' not found`**: call `get_devices` and retry with the exact `id`
  value from the list. If nothing matches, show the user the available devices.
- **`… can't play a sound / can't show messages / doesn't support lost mode`**:
  the device doesn't support that action. Check the flags in `get_devices` and
  tell the user what the device can do instead.
- **`Find My is not available`**: the account doesn't have Find My turned on or
  the service is down — pass the message on.
- **A sign-in or two-factor error**: the tools can't ask for a password or 2FA
  code themselves. Pass the message on: the user needs to run
  `icloud-assistant-signin` (or `python -m icloud_assistant.icloud` from the
  plugin folder) in a terminal, which saves a trusted session the tools then
  reuse. All iCloud tools share the same session.
- **Anything else**, or the tools aren't in your tool list: tell the user that
  the `icloud-assistant` MCP server isn't working, and include the error message.
- Never invent a location or say a device is somewhere when a call failed.

## Examples

User: where's my iPad?
→ `get_devices` → find the iPad's entry → reply with its location and when it
was recorded. Offer `get_devices` with `refresh=true` if it looks stale.

User: I can't find my phone, it's somewhere in the flat
→ `get_devices` → confirm the iPhone's `sound_available` → confirm with the
user → `play_sound_on_device` with its `id`.

User: I left my MacBook at the office — lock it and show my phone number
→ `get_devices` → confirm `lost_mode_available` → confirm the message and
number with the user → `enable_lost_mode` with `phone_number` and `message`.
