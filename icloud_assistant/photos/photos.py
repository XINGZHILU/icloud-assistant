"""Conversion helpers for the Photos tools."""

from typing import TypedDict

from pyicloud.services.photos import PhotoAsset
from pyicloud.services.photos.mappers import record_field_value


class PhotoDict(TypedDict):
    """A photo's metadata, as returned by ``get_photos`` and the write tools."""

    id: str
    filename: str
    size: int | None
    created: str | None
    asset_date: str | None
    added_date: str | None
    dimensions: dict[str, int | None]
    item_type: str
    is_live_photo: bool
    favorite: bool
    versions: int
    version_names: list[str]


def _iso(dt) -> str | None:
    return dt.isoformat() if dt is not None else None


def is_favorite(photo: PhotoAsset) -> bool:
    """The photo's favorite flag. Shared-stream assets carry 'liked' instead."""
    value = record_field_value(photo.asset_record, "isFavorite")
    if value is not None:
        return bool(value)
    return bool(getattr(photo, "liked", False))


def photo_to_dict(photo: PhotoAsset) -> PhotoDict:
    """Convert a pyicloud ``PhotoAsset`` into a tool-friendly dict."""
    width, height = photo.dimensions
    versions = photo.versions
    return {
        "id": photo.id,
        "filename": photo.filename,
        "size": photo.size,
        "created": _iso(photo.created),
        "asset_date": _iso(photo.asset_date),
        "added_date": _iso(photo.added_date),
        "dimensions": {"width": width, "height": height},
        "item_type": photo.item_type,
        "is_live_photo": bool(photo.is_live_photo),
        "favorite": is_favorite(photo),
        "versions": len(versions),
        "version_names": sorted(versions),
    }
