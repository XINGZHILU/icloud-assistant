---
name: apple-contacts
description: Use when you need to look up the user's iCloud contacts — find someone's phone number or email, check whether a contact exists, list contacts, or read the user's own details. Calls the icloud-assistant MCP server, which reads the user's iCloud contacts.
---
# Access the user's contacts with the `icloud-assistant` tools

This skill reads the user's iCloud contacts through the contact tools of the
`icloud-assistant` MCP server. The tools' listed names may have a prefix,
such as the server or plugin name; use whichever names your tool list shows.

| Tool | Use it to |
|---|---|
| `get_contacts` | List or search the user's contacts. |
| `get_personal_info` | Read the user's own 'me' contact card. |

## When to use it

- The user asks for someone's phone number, email or other contact details.
- The user asks who a contact is or whether they have a contact for someone.
- The user asks for their own phone number or email address.
- The user invokes this skill directly with `$apple-contacts`.

## Finding contacts

1. **Search first**: call `get_contacts` with a `query` — part of a name,
   company, phone number or email address. Matching is case-insensitive.
   With no `query` it returns every contact, which can be a very long list,
   so prefer a query.
2. Each contact has `id`, `first_name`, `last_name`, `company_name`,
   `is_company`, `phones` and `emails` (each a list of strings). Fields a
   contact doesn't have come back null or empty.
3. **Company contacts** may have no first or last name — look in
   `company_name`. Some personal contacts store a full name in `last_name`
   alone.
4. For "what's my number" or "what's my email", call `get_personal_info`:
   it returns the same fields for the user's own card.

Contacts are read-only here. If the user asks to add, change or delete a
contact, tell them it isn't supported and that they can do it in the
Contacts app.

## If a tool fails or isn't available

- **`… is not set`**: `ICLOUD_USER` is missing from the credentials file.
  Pass the message on: it names the file, usually
  `~/.icloud-assistant/credentials.env`.
- **A sign-in or two-factor error**: the contact tools can't ask for a
  password or 2FA code themselves. Pass the message on: the user needs to
  run `icloud-assistant-signin` (or `python -m
  icloud_assistant.icloud` from the plugin folder) in a
  terminal, which saves a trusted session the tools then reuse. Contacts
  share that session with Notes and Reminders.
- **Anything else**, or the tools aren't in your tool list: tell the user
  that the `icloud-assistant` MCP server isn't working, and include the
  error message. Suggest they check that the server or plugin is enabled in
  their agent app and that the app's logs show `icloud-assistant`
  connecting.
- Never invent a phone number or email, or say a contact doesn't exist when
  a call failed.

## Examples

User: what's Sarah's number?
→ `get_contacts` with `query` "Sarah" → reply with her `phones`. If several
contacts match, list their names and ask which one.

User: do I have an email for the dentist?
→ `get_contacts` with `query` "dentist" → check `emails` on the match.

User: what's my phone number?
→ `get_personal_info` → reply with the `phones` value.

User: add a contact for my plumber
→ Explain that contacts are read-only here; the user can add it in the
Contacts app.
