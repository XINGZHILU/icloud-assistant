"""Photos tools, called through MCP against a fake pyicloud Photos service."""
import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pyicloud.exceptions import PyiCloudServiceUnavailable
from pyicloud.services.photos import (
    DirectionEnum,
    ListTypeEnum,
    ObjectTypeEnum,
    SharedPhotoStreamAlbum,
    SmartAlbumEnum,
    SmartPhotoAlbum,
)

import icloud_assistant.photos.tools as photos_tools
from conftest import ToolCallError

pytestmark = pytest.mark.anyio


class FakePhoto:
    """An in-memory stand-in for pyicloud's PhotoAsset."""

    def __init__(self, photo_id, filename=None, item_type="image",
                 favorite=False, live_photo=False, size=2048):
        self.id = photo_id
        self.filename = filename or f"{photo_id}.HEIC"
        self.size = size
        self.asset_date = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
        self.added_date = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)
        self.created = self.asset_date
        self.dimensions = (4032, 3024)
        self.item_type = item_type
        self.is_live_photo = live_photo
        self.deleted = False
        self.downloaded: list[str] = []
        self.asset_record = {
            "recordName": photo_id,
            "fields": {"isFavorite": {"value": int(favorite)}},
        }
        self._data = (
            {"original": b"full-video", "medium": b"med-video", "thumb": b"thumb",
             "thumb_image": b"thumb-img", "medium_image": b"med-img"}
            if item_type == "movie"
            else {"original": b"full", "alternative": b"alt", "medium": b"med",
                  "thumb": b"thumb", "sidecar": b"side"}
        )

    @property
    def versions(self):
        return {key: {"filename": self.filename} for key in self._data}

    def download(self, version="original", **_kwargs):
        self.downloaded.append(version)
        return self._data.get(version)

    def download_url(self, version="original"):
        if version not in self._data:
            return None
        return f"https://photos.example/{self.id}/{version}"

    def set_favorite(self, value):
        self.asset_record["fields"]["isFavorite"]["value"] = int(value)
        return True

    def favorite(self):
        return self.set_favorite(True)

    def unfavorite(self):
        return self.set_favorite(False)

    def delete(self):
        self.deleted = True
        return True


class FakeAlbum:
    """An in-memory stand-in for a pyicloud user PhotoAlbum."""

    def __init__(self, album_id, title, photos=()):
        self._id = album_id
        self._name = title
        self._photos = list(photos)
        self.deleted = False

    @property
    def id(self):
        return self._id

    @property
    def name(self):
        return self._name

    @property
    def title(self):
        return self._name

    @property
    def fullname(self):
        return self._name

    @property
    def photos(self):
        yield from self._photos

    def __len__(self):
        return len(self._photos)

    def get(self, key):
        return next((p for p in self._photos if p.id == key), None)

    def rename(self, value):
        self._name = value

    def delete(self):
        self.deleted = True
        return True

    def add_photo(self, photo):
        self._photos.append(photo)
        return True

    def upload(self, path):
        photo = FakePhoto(f"up-{len(self._photos)}", filename=os.path.basename(path))
        self._photos.append(photo)
        return photo


class FakeSmartAlbum(SmartPhotoAlbum):
    """A real SmartPhotoAlbum (so isinstance checks hold) over fake photos."""

    def __init__(self, smart_album, photos=()):
        super().__init__(
            library=SimpleNamespace(
                _client=None,
                service=SimpleNamespace(),
                zone_id={},
                scope="private",
            ),
            name=smart_album,
            obj_type=ObjectTypeEnum.FAVORITE,
            list_type=ListTypeEnum.SMART_ALBUM,
            direction=DirectionEnum.ASCENDING,
            client=None,
            zone_id={},
        )
        self._fake_photos = list(photos)

    @property
    def photos(self):
        yield from self._fake_photos

    def _get_len(self):
        return len(self._fake_photos)


class FakeSharedAlbum(SharedPhotoStreamAlbum):
    """A real SharedPhotoStreamAlbum (so isinstance checks hold) over fake photos."""

    def __init__(self, photos=()):
        super().__init__(
            library=SimpleNamespace(_client=None, service=SimpleNamespace()),
            name="Family",
            album_location="https://shared.example/",
            album_ctag="ctag-1",
            album_guid="shared-1",
            owner_dsid="1",
            creation_date="0",
            allow_contributions=True,
            is_public=True,
            public_url="https://www.icloud.com/sharedalbum/#abc",
        )
        self._fake_photos = list(photos)

    @property
    def photos(self):
        yield from self._fake_photos

    def _get_len(self):
        return len(self._fake_photos)


class FakeAlbumContainer:
    """An in-memory stand-in for pyicloud's AlbumContainer."""

    def __init__(self, albums):
        self._albums = {album.id: album for album in albums}

    def get(self, key, default=None):
        return self._albums.get(key, default)

    def find(self, name):
        for album in self._albums.values():
            if name in (album.fullname, album.name):
                return album
        return None

    def __iter__(self):
        return iter(self._albums.values())


class FakePhotos:
    """An in-memory stand-in for pyicloud's PhotosService."""

    def __init__(self):
        self.library = FakeAlbum("Library", "Library")
        self.favorites = FakeSmartAlbum(SmartAlbumEnum.FAVORITES)
        self.user_albums: list[FakeAlbum] = []
        self.shared: list[FakeSharedAlbum] = []
        self.streams_available = True
        self.uploaded_paths: list[str] = []

    def add(self, photo) -> FakePhoto:
        self.library.add_photo(photo)
        return photo

    @property
    def all(self):
        return self.library

    @property
    def albums(self):
        return FakeAlbumContainer([self.library, self.favorites, *self.user_albums])

    @property
    def shared_streams(self):
        if not self.streams_available:
            raise PyiCloudServiceUnavailable("Shared photo streams are not available")
        return FakeAlbumContainer(self.shared)

    def recently_added(self):
        return self.library

    def create_album(self, name, album_type=None):
        album = FakeAlbum(f"album-{len(self.user_albums) + 1}", name)
        self.user_albums.append(album)
        return album

    def upload(self, path, *, album=None):
        self.uploaded_paths.append(path)
        photo = FakePhoto(f"up-{len(self.uploaded_paths)}",
                          filename=os.path.basename(path))
        self.library.add_photo(photo)
        if album is not None:
            album.add_photo(photo)
        return photo


@pytest.fixture
def photos(monkeypatch) -> FakePhotos:
    """Fake iCloud Photos, wired in wherever the tools call login()."""
    fake = FakePhotos()
    api = SimpleNamespace(photos=fake)
    monkeypatch.setattr(photos_tools, "login", lambda: api)
    return fake


# --- get_photos ---------------------------------------------------------------

async def test_get_photos_defaults_to_the_whole_library(call, photos):
    photos.add(FakePhoto("p1", filename="a.HEIC", favorite=True, live_photo=True))
    photos.add(FakePhoto("p2", filename="b.MOV", item_type="movie"))

    result = await call("get_photos")

    assert [p["id"] for p in result] == ["p1", "p2"]
    assert result[0]["filename"] == "a.HEIC"
    assert result[0]["favorite"] is True
    assert result[0]["is_live_photo"] is True
    assert result[0]["item_type"] == "image"
    assert result[0]["dimensions"] == {"width": 4032, "height": 3024}
    assert result[0]["versions"] == 5
    assert "original" in result[0]["version_names"]


async def test_get_photos_filters_by_item_type_and_limit(call, photos):
    photos.add(FakePhoto("p1"))
    photos.add(FakePhoto("v1", filename="clip.MOV", item_type="movie"))
    photos.add(FakePhoto("p2"))

    videos = await call("get_photos", item_type="video")
    limited = await call("get_photos", limit=2)

    assert [p["id"] for p in videos] == ["v1"]
    assert [p["id"] for p in limited] == ["p1", "v1"]


async def test_get_photos_from_one_album_by_id_or_name(call, photos):
    photos.add(FakePhoto("p1"))
    album = FakeAlbum("album-x", "Holiday", [FakePhoto("h1"), FakePhoto("h2")])
    photos.user_albums.append(album)

    by_id = await call("get_photos", album_id="album-x")
    by_name = await call("get_photos", album_name="Holiday")

    assert [p["id"] for p in by_id] == ["h1", "h2"]
    assert [p["id"] for p in by_name] == ["h1", "h2"]


async def test_get_photos_favorites_only(call, photos):
    photos.add(FakePhoto("p1", favorite=True))
    photos.add(FakePhoto("p2"))
    photos.favorites._fake_photos = [photos.library.get("p1")]

    result = await call("get_photos", favorites_only=True)

    assert [p["id"] for p in result] == ["p1"]


async def test_get_photos_unknown_album(call, photos):
    with pytest.raises(ToolCallError, match="get_photo_albums"):
        await call("get_photos", album_id="nope")


# --- get_photo_albums ---------------------------------------------------------

async def test_get_photo_albums_lists_user_smart_and_shared(call, photos):
    photos.user_albums.append(FakeAlbum("album-x", "Holiday", [FakePhoto("h1")]))
    photos.shared.append(FakeSharedAlbum())

    albums = await call("get_photo_albums")

    by_id = {a["id"]: a for a in albums}
    assert set(by_id) == {"Library", "Favorites", "album-x", "shared-1"}
    assert by_id["album-x"]["photo_count"] == 1
    assert by_id["album-x"]["is_smart"] is False
    assert by_id["Favorites"]["is_smart"] is True
    shared = by_id["shared-1"]
    assert shared["is_shared"] is True
    assert shared["is_public"] is True
    assert shared["public_url"] == "https://www.icloud.com/sharedalbum/#abc"
    assert shared["allow_contributions"] is True
    assert shared["sharing_type"] == "owned"


async def test_get_photo_albums_without_shared_streams(call, photos):
    photos.streams_available = False

    albums = await call("get_photo_albums")

    assert [a["id"] for a in albums] == ["Library", "Favorites"]


# --- create_photo_album -------------------------------------------------------

async def test_create_photo_album(call, photos):
    album = await call("create_photo_album", title="Receipts")

    assert album["title"] == "Receipts"
    assert photos.user_albums[0].name == "Receipts"


# --- update_photo_album -------------------------------------------------------

async def test_update_photo_album_renames_and_adds_photos(call, photos):
    photos.add(FakePhoto("p1"))
    photos.add(FakePhoto("p2"))
    photos.user_albums.append(FakeAlbum("album-x", "Old name"))

    album = await call("update_photo_album", album_id="album-x",
                       title="New name", add_photo_ids=["p1", "p2"])

    assert album["title"] == "New name"
    assert album["photo_count"] == 2
    assert [p.id for p in photos.user_albums[0].photos] == ["p1", "p2"]


async def test_update_photo_album_remove_is_unsupported(call, photos):
    photos.user_albums.append(FakeAlbum("album-x", "Holiday"))

    with pytest.raises(ToolCallError, match="not supported"):
        await call("update_photo_album", album_id="album-x", remove_photo_ids=["p1"])
    assert photos.user_albums[0].name == "Holiday"  # rename was not applied either


async def test_update_photo_album_requires_a_change(call, photos):
    photos.user_albums.append(FakeAlbum("album-x", "Holiday"))

    with pytest.raises(ToolCallError, match="Pass a new title"):
        await call("update_photo_album", album_id="album-x")


async def test_update_photo_album_rejects_smart_and_shared(call, photos):
    photos.shared.append(FakeSharedAlbum())

    with pytest.raises(ToolCallError, match="smart album"):
        await call("update_photo_album", album_id="Favorites", title="x")
    with pytest.raises(ToolCallError, match="Shared albums"):
        await call("update_photo_album", album_id="shared-1", title="x")


# --- delete_photo_album -------------------------------------------------------

async def test_delete_photo_album_keeps_the_photos(call, photos):
    photo = FakePhoto("p1")
    album = FakeAlbum("album-x", "Holiday", [photo])
    photos.user_albums.append(album)
    photos.add(photo)

    deleted = await call("delete_photo_album", album_id="album-x")

    assert deleted["id"] == "album-x"
    assert album.deleted is True
    assert photo.deleted is False  # albums are groupings; photos stay


async def test_delete_photo_album_rejects_smart_and_shared(call, photos):
    photos.shared.append(FakeSharedAlbum())

    with pytest.raises(ToolCallError, match="smart album"):
        await call("delete_photo_album", album_id="Favorites")
    with pytest.raises(ToolCallError, match="Shared albums"):
        await call("delete_photo_album", album_id="shared-1")


async def test_delete_photo_album_unknown(call, photos):
    with pytest.raises(ToolCallError, match="get_photo_albums"):
        await call("delete_photo_album", album_id="nope")


# --- update_photo / delete_photo ----------------------------------------------

async def test_update_photo_favorite(call, photos):
    photo = photos.add(FakePhoto("p1"))

    updated = await call("update_photo", photo_id="p1", favorite=True)
    assert updated["favorite"] is True

    updated = await call("update_photo", photo_id="p1", favorite=False)
    assert updated["favorite"] is False
    assert photo.asset_record["fields"]["isFavorite"]["value"] == 0


async def test_update_photo_requires_favorite(call, photos):
    photos.add(FakePhoto("p1"))

    with pytest.raises(ToolCallError, match="favorite"):
        await call("update_photo", photo_id="p1")


async def test_update_photo_unknown(call, photos):
    with pytest.raises(ToolCallError, match="get_photos"):
        await call("update_photo", photo_id="nope", favorite=True)


async def test_delete_photo_is_a_soft_delete(call, photos):
    photo = photos.add(FakePhoto("p1"))

    deleted = await call("delete_photo", photo_id="p1")

    assert deleted["id"] == "p1"
    assert photo.deleted is True


async def test_delete_photo_unknown(call, photos):
    with pytest.raises(ToolCallError, match="get_photos"):
        await call("delete_photo", photo_id="nope")


# --- upload_photo -------------------------------------------------------------

async def test_upload_photo_to_library(call, photos, tmp_path):
    file = tmp_path / "snap.jpg"
    file.write_bytes(b"jpeg-bytes")

    uploaded = await call("upload_photo", local_path=str(file))

    assert uploaded["filename"] == "snap.jpg"
    assert photos.uploaded_paths == [str(file)]
    assert photos.library.get(uploaded["id"]) is not None


async def test_upload_photo_into_album(call, photos, tmp_path):
    file = tmp_path / "snap.jpg"
    file.write_bytes(b"jpeg-bytes")
    album = FakeAlbum("album-x", "Holiday")
    photos.user_albums.append(album)

    uploaded = await call("upload_photo", local_path=str(file), album_id="album-x")

    assert album.get(uploaded["id"]) is not None


async def test_upload_photo_missing_file_and_bad_album(call, photos, tmp_path):
    file = tmp_path / "snap.jpg"
    file.write_bytes(b"jpeg-bytes")

    with pytest.raises(ToolCallError, match="No file"):
        await call("upload_photo", local_path=str(tmp_path / "gone.jpg"))
    with pytest.raises(ToolCallError, match="normal album"):
        await call("upload_photo", local_path=str(file), album_id="Favorites")


# --- download_photo -----------------------------------------------------------

async def test_download_photo(call, photos, tmp_path):
    photos.add(FakePhoto("p1", filename="snap.HEIC"))

    result = await call("download_photo", photo_id="p1",
                        save_to=str(tmp_path / "out.HEIC"))

    assert (tmp_path / "out.HEIC").read_bytes() == b"full"
    assert result["saved_to"] == str(tmp_path / "out.HEIC")
    assert result["bytes_written"] == len(b"full")
    assert result["version"] == "original"


async def test_download_photo_picks_a_version_and_directory(call, photos, tmp_path):
    photo = photos.add(FakePhoto("p1", filename="snap.HEIC"))

    result = await call("download_photo", photo_id="p1",
                        save_to=str(tmp_path), version="thumb")

    assert (tmp_path / "snap.HEIC").read_bytes() == b"thumb"
    assert result["saved_to"] == str(tmp_path / "snap.HEIC")
    assert photo.downloaded == ["thumb"]


async def test_download_photo_bad_version(call, photos, tmp_path):
    photos.add(FakePhoto("p1"))

    with pytest.raises(ToolCallError, match="no 'weird' version"):
        await call("download_photo", photo_id="p1",
                   save_to=str(tmp_path / "x"), version="weird")
