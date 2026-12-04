"""Album helpers for the Photos tools.

Albums live in two places on the service: ``service.albums`` holds the root
library's smart albums (Library, Favorites, Videos, ...) plus the user's own
albums and folders, while ``service.shared_streams`` holds the legacy shared
albums (iCloud Shared Albums) when the account advertises that host.
"""

from typing import TypedDict

from pyicloud.exceptions import PyiCloudException
from pyicloud.services.photos import (
    AlbumContainer,
    BasePhotoAlbum,
    PhotoAlbumFolder,
    PhotosService,
    SharedPhotoStreamAlbum,
    SmartPhotoAlbum,
)

from icloud_assistant.app import ToolError


class AlbumDict(TypedDict):
    """A photo album, as returned by ``get_photo_albums``."""

    id: str
    title: str
    photo_count: int | None
    is_smart: bool
    is_folder: bool
    is_shared: bool
    is_public: bool | None
    public_url: str | None
    allow_contributions: bool | None
    sharing_type: str | None
    like_count: int | None


def album_to_dict(album: BasePhotoAlbum) -> AlbumDict:
    """Convert a pyicloud photo album into a tool-friendly dict."""
    try:
        count: int | None = len(album)
    except Exception:  # the count endpoint may not answer for every album
        count = None
    return {
        "id": album.id,
        "title": album.title,
        "photo_count": count,
        "is_smart": isinstance(album, SmartPhotoAlbum),
        "is_folder": isinstance(album, PhotoAlbumFolder),
        "is_shared": isinstance(album, SharedPhotoStreamAlbum),
        "is_public": getattr(album, "is_public", None),
        "public_url": getattr(album, "public_url", None),
        "allow_contributions": getattr(album, "allow_contributions", None),
        "sharing_type": getattr(album, "sharing_type", None),
        "like_count": getattr(album, "like_count", None),
    }


def shared_streams(service: PhotosService) -> AlbumContainer:
    """The shared-stream albums, or an empty container when unavailable."""
    try:
        return service.shared_streams
    except PyiCloudException:
        return AlbumContainer()


def find_album(
    service: PhotosService,
    *,
    album_id: str | None = None,
    album_name: str | None = None,
) -> BasePhotoAlbum:
    """Resolve an album ID or name to an album, or raise ``ToolError``."""
    try:
        containers = [service.albums, shared_streams(service)]
    except PyiCloudException as error:
        raise ToolError(f"Could not read the photo albums: {error}")
    for container in containers:
        album = container.get(album_id) if album_id is not None else None
        if album is None and album_name is not None:
            album = container.find(album_name)
        if album is not None:
            return album
    which = album_id if album_id is not None else album_name
    raise ToolError(
        f"Photo album '{which}' not found. "
        "Call get_photo_albums for the album IDs and names."
    )
