---
name: icloud-photos
description: Use when you need to access the user's iCloud Photos, to list photos or albums, favorite a photo, upload or download a photo file, create or rename an album, add photos to an album, or delete a photo or album. Calls the icloud-assistant MCP server, which reads and writes the user's iCloud photo library.
---
# Access the user's photos with the `icloud-assistant` tools

This skill reads and writes the user's iCloud Photos through the photo tools
of the `icloud-assistant` MCP server. The tools' listed names may have a
prefix, such as the server or plugin name; use whichever names your tool
list shows.

| Tool | Use it to |
|---|---|
| `get_photos` | List photos in the library or one album, with optional favorites/type filters. |
| `get_photo_albums` | List the user's photo albums, smart albums and shared albums, with their IDs. |
| `create_photo_album` | Create a new photo album. |
| `update_photo_album` | Rename an album and/or add photos to it by ID. |
| `delete_photo_album` | Delete an album (the photos stay in the library). |
| `update_photo` | Mark a photo as a favorite, or unfavorite it. |
| `delete_photo` | Move a photo to Recently Deleted by its ID. |
| `upload_photo` | Upload a local image or video file to the library or an album. |
| `download_photo` | Save a photo or video to a file on this computer. |

## When to use it

- The user asks what photos or albums they have, or to find a photo.
- The user asks to favorite a photo, organize photos into an album, or make
  a new album.
- The user asks to put a local image or video file into their iCloud
  Photos, or save one of their photos to disk.
- The user invokes this skill directly with `$icloud-photos`.

## Listing photos and albums

1. **List albums** with `get_photo_albums` to get the `id` values the other
   tools take as `album_id`. Entries flagged `is_smart` are iCloud's own
   albums (Library, Favorites, Videos, ...) — they work for `get_photos`
   but can't be changed or deleted. `is_shared` entries are shared albums,
   which carry `public_url` and `allow_contributions`.
2. **List photos** with `get_photos`. With no album it returns the whole
   library, newest first (default limit 100). Pass `album_id` or
   `album_name` for one album, `favorites_only` for favorites only, and
   `item_type` `"photo"` or `"video"` to filter by kind.
3. **Each entry** has `id`, `filename`, `size`, `created`, `asset_date`,
   `added_date`, `dimensions`, `item_type`, `is_live_photo`, `favorite`,
   and `version_names` — the renditions `download_photo` can fetch.

## Albums

1. **Create** with `create_photo_album` and the album name.
2. **Rename or add photos** with `update_photo_album`: pass `name` and/or
   `add_photo_ids` (photo IDs from `get_photos`); null leaves it unchanged.
   Removing photos from an album isn't supported — the user does that in
   the Photos app.
3. **Delete an album** with `delete_photo_album`. Albums are only
   groupings: the photos inside stay in the library.

## Photos

1. **Favorite** with `update_photo` and `favorite` true or false. It's the
   only per-photo change available; captions and edits happen in Photos.
2. **Upload** with `upload_photo`: `local_path` is a file on this computer;
   `album_id` optionally files it into one normal album too.
3. **Download** with `download_photo`: `save_to` is a file path or an
   existing directory, `version` is one of the photo's `version_names`
   (`original` is full quality; `medium`/`thumb` are smaller).
4. **Delete** with `delete_photo`: a soft delete — the photo moves to
   Recently Deleted, where the user can restore it for about 30 days. It
   can't be deleted permanently here.

## If a tool fails or isn't available

- **`Photo album '…' not found` / `Photo '…' not found`**: call
  `get_photo_albums` or `get_photos` and retry with the exact `id`.
- **`… is a smart album` / `Shared albums can't be changed`**: pick a
  normal user album, or tell the user to change it in the Photos app.
- **`iCloud Photo Library is still indexing`**: try again in a few minutes.
- **A sign-in or two-factor error**: the photo tools can't ask for a
  password or 2FA code themselves. Pass the message on: the user needs to
  run `icloud-assistant-signin` (or `python -m
  icloud_assistant.icloud` from the plugin folder) in a
  terminal, which saves a trusted session the tools then reuse.
- **Anything else**, or the tools aren't in your tool list: tell the user
  that the `icloud-assistant` MCP server isn't working, and include the
  error message. Suggest they check that the server or plugin is enabled in
  their agent app and that the app's logs show `icloud-assistant`
  connecting.
- Never invent photo contents or say a photo doesn't exist when a call
  failed.

## Examples

User: what photos did I take recently?
→ `get_photos` → answer from filenames, dates and sizes.

User: make an album called "Recipes" and put my favorite photos in it
→ `create_photo_album` → `get_photos` with `favorites_only` →
`update_photo_album` with the new album's `id` and `add_photo_ids` →
confirm with the user.

User: download my holiday video so I can send it
→ `get_photos` with `item_type: "video"` to find it → `download_photo`
with its `id` and a `save_to` path → tell the user where it landed.

User: delete that blurry screenshot
→ `get_photos` to find it, confirm it's the right one with the user →
`delete_photo` with its `id` → tell the user it's in Recently Deleted.
