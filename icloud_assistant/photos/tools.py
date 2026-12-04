"""iCloud Photos tools: the user's photo library and albums, through pyicloud."""
import os
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field
from pyicloud.exceptions import (
    PyiCloudAPIResponseException,
    PyiCloudException,
    PyiCloudServiceNotActivatedException,
)
from pyicloud.services.photos import (
    PhotoAlbumFolder,
    PhotosAuthError,
    PhotosRateLimited,
    PhotosServiceException,
    PhotosZoneNotFoundError,
    SharedPhotoStreamAlbum,
    SmartAlbumEnum,
    SmartPhotoAlbum,
)

from icloud_assistant.app import ToolError
from icloud_assistant.icloud import SIGN_IN_COMMAND, login
from icloud_assistant.photos.albums import (
    AlbumDict,
    album_to_dict,
    find_album,
    shared_streams,
)
from icloud_assistant.photos.photos import PhotoDict, is_favorite, photo_to_dict

AlbumId = Annotated[str, Field(
    description=(
        "ID of a photo album, exactly as it appears in the 'id' field of "
        "get_photo_albums. This is not the album's title."
    ),
)]
PhotoId = Annotated[str, Field(
    description="ID of the photo, as returned in the 'id' field by get_photos or upload_photo.",
)]
Limit = Annotated[int, Field(
    ge=1,
    le=1000,
    description="Maximum number of photos to return.",
)]


def _run(action: str, call):
    """Run one pyicloud Photos call, mapping Photos errors to ToolError."""
    try:
        return call()
    except PhotosZoneNotFoundError:
        raise ToolError("iCloud Photos isn't available for this account (no Photos zone).")
    except PhotosRateLimited as error:
        raise ToolError(
            f"iCloud Photos rate-limited the request; try again in a few minutes. ({error})"
        )
    except PhotosAuthError as error:
        raise ToolError(
            f"iCloud Photos refused the request ({error}). Ask the user to run "
            f"`{SIGN_IN_COMMAND}` in a terminal on this computer, then try again."
        )
    except PyiCloudServiceNotActivatedException:
        raise ToolError(
            "iCloud Photo Library is still indexing; try again in a few minutes."
        )
    except PhotosServiceException as error:
        raise ToolError(f"{action} failed: {error}")
    except PyiCloudAPIResponseException as error:
        raise ToolError(f"Could not reach iCloud Photos: {error}")
    except PyiCloudException as error:
        raise ToolError(f"{action} failed: {error}")


def _service():
    """The signed-in Photos service."""
    return _run("Reading the photo library", lambda: login().photos)


def _all_album(service):
    """The library's 'All Photos' album, or None if it isn't offered."""
    try:
        return service.all
    except (KeyError, PyiCloudException):
        return None


def _favorites_album(service):
    """The Favorites smart album, or None if it isn't offered."""
    try:
        return service.albums.get(SmartAlbumEnum.FAVORITES.value)
    except PyiCloudException:
        return None


def _photo_or_fail(service, photo_id: str):
    """Fetch a photo by ID: the library first, then shared-stream albums."""
    all_album = _all_album(service)
    photo = (
        _run("Looking up the photo", lambda: all_album.get(photo_id))
        if all_album is not None
        else None
    )
    if photo is None:
        for album in shared_streams(service):
            photo = _run("Looking up the photo", lambda a=album: a.get(photo_id))
            if photo is not None:
                break
    if photo is None:
        raise ToolError(
            f"Photo '{photo_id}' not found. Call get_photos for the photo IDs."
        )
    return photo


def _mutable_album_or_fail(service, album_id: str):
    """A user album that can be changed; smart and shared albums cannot."""
    album = find_album(service, album_id=album_id)
    if isinstance(album, SharedPhotoStreamAlbum):
        raise ToolError(
            "Shared albums can't be changed here; the user can manage them in the Photos app."
        )
    if isinstance(album, SmartPhotoAlbum):
        raise ToolError(
            f"'{album.title}' is a smart album managed by iCloud; it can't be changed or deleted."
        )
    return album


def get_photos(
        album_id: Annotated[str | None, Field(
            description=(
                "ID of an album from get_photo_albums to list only that album's photos. "
                "Pass null (with album_name) to list the whole library."
            ),
        )] = None,
        album_name: Annotated[str | None, Field(
            description=(
                "Title of an album from get_photo_albums, used when album_id is not known. "
                "Pass null (with album_id) to list the whole library."
            ),
        )] = None,
        limit: Limit = 100,
        favorites_only: Annotated[bool, Field(
            description="True to return only photos the user marked as favorites.",
        )] = False,
        item_type: Annotated[Literal["photo", "video"] | None, Field(
            description="'photo' for still images only, 'video' for movies only, null for both.",
        )] = None,
) -> list[PhotoDict]:
    """List photos in the user's iCloud Photos library, newest first.

    With no album_id or album_name it lists the whole library; pass an album 'id'
    or title from get_photo_albums to list one album (including smart albums like
    Favorites or Videos, and shared albums). Each entry has the photo's id,
    filename, size in bytes, created/asset_date (when it was captured),
    added_date, dimensions, item_type ('image' or 'movie'), is_live_photo,
    favorite, and how many download versions exist with their names.
    """
    service = _service()
    if album_id is not None or album_name is not None:
        album = find_album(service, album_id=album_id, album_name=album_name)
    elif favorites_only:
        album = _favorites_album(service) or _all_album(service)
    else:
        album = _all_album(service)
    if album is None:
        raise ToolError("The photo library isn't available right now; try again shortly.")

    wanted_type = {"photo": "image", "video": "movie"}.get(item_type)

    def collect():
        found = []
        for photo in album.photos:
            if wanted_type is not None and photo.item_type != wanted_type:
                continue
            if favorites_only and not is_favorite(photo):
                continue
            found.append(photo)
            if len(found) >= limit:
                break
        return found

    photos = _run("Listing photos", collect)
    return [photo_to_dict(photo) for photo in photos]


def get_photo_albums() -> list[AlbumDict]:
    """List the user's iCloud photo albums, including shared albums.

    Returns each album's id (the value other tools take as album_id), title,
    photo_count when the count could be read, and flags: is_smart for iCloud's
    own albums such as Library, Favorites and Videos, is_folder for folder
    albums that group other albums, and is_shared for shared albums, which
    also carry is_public, public_url, allow_contributions, sharing_type and
    like_count when the account reports them. Smart and shared albums can't
    be renamed, deleted or have photos added through these tools.
    """
    service = _service()
    albums = _run("Listing albums", lambda: list(service.albums))
    albums += list(shared_streams(service))
    return [album_to_dict(album) for album in albums]


def create_photo_album(
        title: Annotated[str, Field(
            description="Title for the new album, as it will appear in the Photos app.",
        )],
) -> AlbumDict:
    """Create a new album in the user's iCloud Photos library.

    This writes to the user's real library and syncs to all their devices, so
    confirm the name with them first if anything is unclear. Returns the new
    album's details, including the id other tools take as album_id.
    """
    service = _service()
    album = _run("Creating the album", lambda: service.create_album(title))
    if album is None:
        raise ToolError(
            "iCloud did not confirm the new album. Call get_photo_albums to check "
            "whether it was created before retrying."
        )
    return album_to_dict(album)


def update_photo_album(
        album_id: AlbumId,
        title: Annotated[str | None, Field(
            description="New title for the album. Pass null to leave it unchanged.",
        )] = None,
        add_photo_ids: Annotated[list[str] | None, Field(
            description=(
                "IDs of photos (from get_photos) to add to the album. "
                "Pass null to leave the membership unchanged."
            ),
        )] = None,
        remove_photo_ids: Annotated[list[str] | None, Field(
            description=(
                "IDs of photos to remove from the album. Removing photos from an "
                "album is not supported by the iCloud service, so any value here "
                "fails; pass null to leave the membership unchanged."
            ),
        )] = None,
) -> AlbumDict:
    """Rename a photo album and/or add photos to it, in one call.

    Get the album's id from get_photo_albums, then pass only what should change:
    every parameter left null keeps its current value. Smart albums (Library,
    Favorites, Videos, ...) and shared albums can't be changed. This writes to
    the user's real library, so confirm the changes with them first if anything
    is unclear. Returns the album's details.
    """
    if title is None and not add_photo_ids and not remove_photo_ids:
        raise ToolError("Pass a new title, photo IDs to add, or photo IDs to remove.")
    if remove_photo_ids:
        raise ToolError(
            "Removing photos from an album is not supported by this service. "
            "The user can remove them in the Photos app."
        )
    service = _service()
    album = _mutable_album_or_fail(service, album_id)
    if title is not None and title != album.name:
        _run("Renaming the album", lambda: album.rename(title))
    for photo_id in add_photo_ids or []:
        photo = _photo_or_fail(service, photo_id)
        added = _run(
            f"Adding photo '{photo_id}' to the album",
            lambda p=photo: album.add_photo(p),
        )
        if not added:
            raise ToolError(f"iCloud did not add photo '{photo_id}' to the album.")
    return album_to_dict(album)


def delete_photo_album(album_id: AlbumId) -> AlbumDict:
    """Delete one of the user's photo albums.

    Albums are only groupings: deleting one does NOT delete its photos, which
    stay in the library. Smart albums (Library, Favorites, Videos, ...) and
    shared albums can't be deleted. Always confirm with the user which album to
    delete before calling this. Returns the deleted album's details. Fails if
    no album has that id.
    """
    service = _service()
    album = _mutable_album_or_fail(service, album_id)
    deleted = album_to_dict(album)
    success = _run("Deleting the album", album.delete)
    if not success:
        raise ToolError(f"iCloud did not delete album '{album_id}'.")
    return deleted


def update_photo(
        photo_id: PhotoId,
        favorite: Annotated[bool | None, Field(
            description=(
                "True to mark the photo as a favorite, false to remove it from "
                "favorites. Pass null to leave it unchanged."
            ),
        )] = None,
) -> PhotoDict:
    """Change a photo's favorite status.

    Get the photo's id from get_photos, or reuse the id upload_photo returned.
    Favorite is the only field that can be edited; captions and other metadata
    must be changed in the Photos app. This writes to the user's real library,
    so confirm the change with them first if anything is unclear. Returns the
    photo's details. Fails if no photo has that id.
    """
    if favorite is None:
        raise ToolError(
            "Pass 'favorite' to change something; no other photo fields can be edited."
        )
    service = _service()
    photo = _photo_or_fail(service, photo_id)
    success = _run("Updating the photo", lambda: photo.set_favorite(favorite))
    if not success:
        raise ToolError("iCloud did not update the photo.")
    return photo_to_dict(photo)


def delete_photo(photo_id: PhotoId) -> PhotoDict:
    """Delete a photo from the user's iCloud Photos library.

    Get the photo's id from get_photos. This is a soft delete: the photo moves
    to Recently Deleted in the Photos app, where the user can restore it for a
    limited time (about 30 days); it cannot be deleted permanently here.
    Always confirm with the user which photo to delete before calling this.
    Returns the deleted photo's details. Fails if no photo has that id.
    """
    service = _service()
    photo = _photo_or_fail(service, photo_id)
    deleted = photo_to_dict(photo)
    success = _run("Deleting the photo", photo.delete)
    if not success:
        raise ToolError("iCloud did not delete the photo.")
    return deleted


def upload_photo(
        local_path: Annotated[str, Field(
            description=(
                "Path on this computer to the image or video file to upload, "
                "for example '/Users/name/Pictures/holiday.jpg'."
            ),
        )],
        album_id: Annotated[str | None, Field(
            description=(
                "ID of an album from get_photo_albums to also file the photo into. "
                "Pass null to add it to the library only."
            ),
        )] = None,
) -> PhotoDict:
    """Upload a photo or video file into the user's iCloud Photos library.

    This writes to the user's real library and syncs to all their devices, so
    confirm with the user before uploading. Uploads go to the library itself,
    or also into one normal album when album_id is given — not into smart or
    shared albums. Returns the uploaded photo's details when iCloud confirms
    it. Fails if the file doesn't exist.
    """
    service = _service()
    if not os.path.isfile(local_path):
        raise ToolError(f"No file at '{local_path}'.")
    if album_id is None:
        photo = _run("Uploading the photo", lambda: service.upload(local_path))
    else:
        album = find_album(service, album_id=album_id)
        if isinstance(album, (SharedPhotoStreamAlbum, SmartPhotoAlbum, PhotoAlbumFolder)):
            raise ToolError(
                "Photos can only be uploaded into the library or a normal album — "
                "pick a user album from get_photo_albums, or pass null for the library."
            )
        photo = _run("Uploading the photo", lambda: album.upload(local_path))
    if photo is None:
        raise ToolError(
            "iCloud did not confirm the upload. The photo may still appear once "
            "indexing finishes; check with get_photos before retrying."
        )
    return photo_to_dict(photo)


def download_photo(
        photo_id: PhotoId,
        save_to: Annotated[str, Field(
            description=(
                "Where to write the file on this computer: a full file path, or an "
                "existing directory to save into under the photo's filename."
            ),
        )],
        version: Annotated[str, Field(
            description=(
                "Which rendition to download; one of the photo's 'version_names' "
                "from get_photos. For photos usually 'original', 'medium' or "
                "'thumb'; for videos 'original', 'medium', 'thumb' or the "
                "'*_image' poster frames."
            ),
        )] = "original",
) -> dict:
    """Download a photo or video from the library to a file on this computer.

    Get the photo's id from get_photos; the 'version_names' there list which
    renditions exist. 'original' is the full-quality file as it was uploaded;
    'medium' and 'thumb' are smaller JPEG versions, and Live Photos and videos
    have extra versions. Returns the saved path, byte count and version. Fails
    if no photo has that id or the version doesn't exist.
    """
    service = _service()
    photo = _photo_or_fail(service, photo_id)
    available = photo.versions
    if version not in available:
        raise ToolError(
            f"This photo has no '{version}' version; available: "
            f"{', '.join(sorted(available)) or 'none'}."
        )
    data = _run("Downloading the photo", lambda: photo.download(version))
    if data is None:
        raise ToolError(f"Could not download the '{version}' version of this photo.")
    target = Path(save_to)
    if target.is_dir():
        target = target / photo.filename
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "id": photo.id,
        "filename": photo.filename,
        "version": version,
        "saved_to": str(target),
        "bytes_written": len(data),
    }


TOOLS = (
    get_photos,
    get_photo_albums,
    create_photo_album,
    update_photo_album,
    delete_photo_album,
    update_photo,
    delete_photo,
    upload_photo,
    download_photo,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
