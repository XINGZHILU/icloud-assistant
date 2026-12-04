---
name: hide-my-email
description: Use when you need to manage the user's iCloud Hide My Email aliases — create a new private relay address for a sign-up or newsletter, list existing aliases, relabel one, or turn one off or back on. Calls the icloud-hidemyemail MCP server, which reads and writes the user's iCloud Hide My Email settings.
---
# Manage Hide My Email with the `icloud-hidemyemail` tools

This skill manages the user's iCloud Hide My Email aliases through the tools
of the `icloud-hidemyemail` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool
list shows.

| Tool | Use it to |
|---|---|
| `generate_email_alias` | Generate a candidate @privaterelay.appleid.com address. |
| `reserve_email_alias` | Keep a generated address as a new alias, with a label and optional note. |
| `update_email_alias` | Change an alias's label or note, or deactivate/reactivate it. |
| `list_email_aliases` | List the user's existing aliases, with their ids and active state. |

## When to use it

- The user wants a disposable email address for a sign-up, shop, newsletter
  or anything they don't want their real address given to.
- The user asks which Hide My Email addresses they have, or what one is for.
- The user wants to rename an alias's label, turn one off because it gets
  spam, or turn a deactivated one back on.
- The user invokes this skill directly with `$hide-my-email`.

## Creating a new alias takes two calls

1. `generate_email_alias` returns a candidate `address`. Nothing is saved
   yet — if the user doesn't like it, generate again for a different one.
2. `reserve_email_alias` keeps that address: pass the `address` and a
   `label` that says where it's used (e.g. "Netflix", "Acme newsletter"),
   plus an optional `note`. Confirm the label with the user first.
3. The result includes the alias's `id`, which `update_email_alias` needs.

## Changing or switching off an alias

- `list_email_aliases` returns each alias's `id`, `address`, `label`,
  `note`, `active` and `forward_to` (the real address mail is relayed to).
- `update_email_alias` takes that `id` as `anonymous_id`; pass only the
  fields to change — anything left null keeps its current value, and an
  empty-string `note` clears it.
- `active: false` **deactivates** the alias: mail sent to it stops
  forwarding, but the alias stays on the account. `active: true` brings it
  back. Deactivation is reversible — prefer it over deletion for an alias
  that only gets spam.
- There is **no delete tool**: deleting an alias is permanent and can't be
  undone, so the user must do it themselves in iCloud settings
  (appleid.apple.com or System Settings → iCloud → Hide My Email). If they
  ask, explain that and suggest deactivating instead.

## If a tool fails or isn't available

- **`… is not set`**: `ICLOUD_USER` is missing from the credentials file.
  Pass the message on: it names the file, usually
  `~/.icloud-assistant/credentials.env`.
- **A sign-in or two-factor error**: the tools can't ask for a password or
  2FA code themselves. Pass the message on: the user needs to run
  `icloud-assistant-signin` (or `python -m icloud_assistant.icloud` from
  the plugin folder) in a terminal, which saves a trusted session the
  tools then reuse. Hide My Email shares that session with the other
  account tools.
- **Anything else**, or the tools aren't in your tool list: tell the user
  that the `icloud-hidemyemail` MCP server isn't working, and include the
  error message. Suggest they check that the server or plugin is enabled
  in their agent app and that the app's logs show `icloud-hidemyemail`
  connecting.
- Never invent an alias address, or say one exists when a call failed.

## Examples

User: I need a throwaway email for this free trial
→ `generate_email_alias` → show the address → `reserve_email_alias` with
`label` naming the service → confirm it's reserved.

User: what Hide My Email addresses do I have?
→ `list_email_aliases` → list each `address` with its `label` and whether
it's `active`.

User: stop the newsletter alias from forwarding
→ `list_email_aliases` to find its `id` → `update_email_alias` with
`active: false` → tell the user it can be reactivated any time.

User: delete that alias completely
→ Explain there is no delete tool because deletion is permanent; offer to
deactivate it, or point them to iCloud settings.
