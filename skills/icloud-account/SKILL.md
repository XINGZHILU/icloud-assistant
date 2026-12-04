---
name: icloud-account
description: Use when you need to check the user's iCloud account — how much storage is used or left, which devices are on the account, or who is in their family group. Calls the icloud-assistant MCP server, which reads the user's iCloud account information.
---
# Read the user's iCloud account with the `icloud-assistant` tools

This skill reads the user's iCloud account information through the account
tools of the `icloud-assistant` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool list
shows.

| Tool | Use it to |
|---|---|
| `get_storage_info` | Read the iCloud+ plan, total/used/available storage, usage by type and quota flags. |
| `get_account_devices` | List the devices signed in to the Apple account. |
| `get_family_members` | List family members and their sharing and parental-control flags, optionally with photos. |

## When to use it

- The user asks how much iCloud storage they have left, or what's using it.
- The user asks which devices are on their Apple account.
- The user asks who is in their family group, or about sharing settings.
- The user invokes this skill directly with `$icloud-account`.

## Notes

- `get_storage_info` returns `plan`, `total`/`used`/`available` in bytes plus
  percentages, a per-type `usage` list, and the flags `quota_almost_full`,
  `quota_over` and `quota_paid`. Pass `refresh=true` to fetch fresh numbers
  rather than the cached ones.
- `get_family_members` returns each member's name, `apple_id`,
  `age_classification` and the `has_*` sharing/parental flags. Photos are
  skipped by default; pass `include_photos=true` to get `photo_base64`, or
  `photo_dir` to save them to files.
- `get_account_devices` lists devices from the account (model, OS version,
  serial). For live locations and battery levels use the Find My tools
  (`find-my-devices` skill) instead.
