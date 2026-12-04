"""Account tools, called through MCP against a fake pyicloud Account service."""
import base64
from pathlib import Path
from types import SimpleNamespace

import pytest
from pyicloud.exceptions import PyiCloudAPIResponseException
from pyicloud.services.account import AccountDevice, AccountStorage, FamilyMember

from conftest import ToolCallError

import icloud_assistant.account.tools as account_tools

pytestmark = pytest.mark.anyio

PHOTO_BYTES = b"\xff\xd8\xff\xe0fake-jpeg-bytes"


class FakeAccountService:
    """An in-memory stand-in for pyicloud's AccountService.

    Wraps the real pyicloud model classes (AccountStorage, AccountDevice,
    FamilyMember) around canned Apple payloads, so the tools see the same
    attribute surface as in production. Doubles as the members' HTTP session:
    FamilyMember.get_photo calls session.get(...).
    """

    def __init__(self):
        self.storage_data = {
            "storageUsageByMedia": [
                {"mediaKey": "photos", "displayLabel": "Photos",
                 "displayColor": "ffcc00", "usageInBytes": 300},
                {"mediaKey": "backup", "displayLabel": "Backups",
                 "displayColor": "5856d6", "usageInBytes": 200},
            ],
            "storageUsageInfo": {
                "compStorageInBytes": 0,
                "usedStorageInBytes": 500,
                "totalStorageInBytes": 1000,
                "commerceStorageInBytes": 0,
            },
            "quotaStatus": {
                "overQuota": False,
                "haveMaxQuotaTier": False,
                "almost-full": True,
                "paidQuota": True,
            },
        }
        self.plan_data = {
            "featureKey": "cloud.storage",
            "summary": {"includedInPlan": True, "limit": 200, "limitUnits": "GIB"},
            "includedWithAccountPurchasedPlan": {
                "includedInPlan": True, "limit": 200, "limitUnits": "GIB",
            },
        }
        self.device_data = [
            {
                "serialNumber": "C02ABC123",
                "osVersion": "OSX;15.3",
                "name": "Quentin's MacBook Pro",
                "imei": "",
                "model": "MacBookPro15,1",
                "udid": "MacBookPro15,1Quentin",
                "modelDisplayName": 'MacBook Pro 15"',
            },
            {
                "serialNumber": "F2LXYZ789",
                "osVersion": "iOS;18.1",
                "name": "Quentin's iPhone",
                "imei": "351234567890123",
                "model": "iPhone12,1",
                "udid": "iPhone12,1Quentin",
                "modelDisplayName": "iPhone 11",
            },
        ]
        self.member_data = [
            {
                "lastName": "Tarantino",
                "dsid": "quentintarantino",
                "fullName": "Quentin Tarantino",
                "ageClassification": "ADULT",
                "appleId": "quentin@me.com",
                "familyId": "family_1",
                "firstName": "Quentin",
                "hasParentalPrivileges": True,
                "hasScreenTimeEnabled": False,
                "hasAskToBuyEnabled": False,
                "hasSharePurchasesEnabled": True,
                "hasShareMyLocationEnabled": True,
            },
            {
                "lastName": "Thurman",
                "dsid": "umathurman",
                "fullName": "Uma Thurman",
                "ageClassification": "CHILD",
                "appleId": "uma@icloud.com",
                "familyId": "family_1",
                "firstName": "Uma",
                "hasParentalPrivileges": False,
                "hasScreenTimeEnabled": True,
                "hasAskToBuyEnabled": True,
                "hasSharePurchasesEnabled": False,
                "hasShareMyLocationEnabled": False,
            },
        ]
        self.photo_response = SimpleNamespace(
            content=PHOTO_BYTES, headers={"Content-Type": "image/jpeg"},
        )
        self.storage_error = None
        self.devices_error = None
        self.family_error = None
        self.refreshes = 0
        self._storage = None

    @property
    def storage(self):
        if self._storage is None:
            return self.refresh_storage()
        return self._storage

    def refresh_storage(self):
        if self.storage_error:
            raise self.storage_error
        self.refreshes += 1
        self._storage = AccountStorage(self.storage_data)
        return self._storage

    @property
    def summary_plan(self):
        return self.plan_data

    @property
    def devices(self):
        if self.devices_error:
            raise self.devices_error
        return [AccountDevice(d) for d in self.device_data]

    @property
    def family(self):
        if self.family_error:
            raise self.family_error
        return [
            FamilyMember(m, self, {}, "https://example.test/photo")
            for m in self.member_data
        ]

    def get(self, url, params=None, stream=None):
        """The members' photo download, standing in for PyiCloudSession.get."""
        if isinstance(self.photo_response, Exception):
            raise self.photo_response
        return self.photo_response


@pytest.fixture
def account(monkeypatch) -> FakeAccountService:
    """Fake iCloud Account service, wired in wherever the tools call login()."""
    fake = FakeAccountService()
    api = SimpleNamespace(account=fake)
    monkeypatch.setattr(account_tools, "login", lambda: api)
    return fake


# --- get_storage_info ----------------------------------------------------------

async def test_get_storage_info(call, account):
    info = await call("get_storage_info")

    assert info["plan"] == "iCloud+ 200 GB"
    assert info["total_storage_in_bytes"] == 1000
    assert info["used_storage_in_bytes"] == 500
    assert info["used_storage_in_percent"] == 50.0
    assert info["available_storage_in_bytes"] == 500
    assert info["available_storage_in_percent"] == 50.0
    assert info["quota_almost_full"] is True
    assert info["quota_over"] is False
    assert info["quota_paid"] is True
    by_key = {u["key"]: u for u in info["usages_by_media"]}
    assert by_key["photos"]["usage_in_bytes"] == 300
    assert by_key["photos"]["label"] == "Photos"
    assert by_key["backup"]["color"] == "5856d6"


async def test_get_storage_info_refresh_fetches_fresh(call, account):
    await call("get_storage_info")
    await call("get_storage_info")
    assert account.refreshes == 1  # the second read hit the cache

    await call("get_storage_info", refresh=True)
    assert account.refreshes == 2


async def test_get_storage_info_free_plan_name(call, account):
    account.storage_data["quotaStatus"]["paidQuota"] = False
    account.plan_data["summary"] = {"includedInPlan": True, "limit": 5, "limitUnits": "GIB"}

    info = await call("get_storage_info")
    assert info["plan"] == "iCloud 5 GB"


async def test_get_storage_info_plan_lookup_failure_degrades(call, account):
    account.plan_data = "not a dict"

    info = await call("get_storage_info")
    assert info["plan"] == "iCloud+"  # paid flag alone still brands it
    assert info["used_storage_in_bytes"] == 500


async def test_get_storage_info_error_is_reported(call, account):
    account.storage_error = PyiCloudAPIResponseException("service down", code=500)

    with pytest.raises(ToolCallError, match="Could not read the iCloud storage info"):
        await call("get_storage_info")


# --- get_account_devices -------------------------------------------------------

async def test_get_account_devices(call, account):
    devices = await call("get_account_devices")

    assert len(devices) == 2
    mac, iphone = devices
    assert mac["name"] == "Quentin's MacBook Pro"
    assert mac["model"] == "MacBookPro15,1"
    assert mac["model_display_name"] == 'MacBook Pro 15"'
    assert mac["serial_number"] == "C02ABC123"
    assert mac["os"] == "OSX"
    assert mac["os_version"] == "15.3"
    assert mac["imei"] is None  # empty string on the device becomes null
    assert iphone["os"] == "iOS"
    assert iphone["os_version"] == "18.1"
    assert iphone["imei"] == "351234567890123"


async def test_get_account_devices_error_is_reported(call, account):
    account.devices_error = PyiCloudAPIResponseException("service down", code=500)

    with pytest.raises(ToolCallError, match="Could not read the account's devices"):
        await call("get_account_devices")


# --- get_family_members --------------------------------------------------------

async def test_get_family_members(call, account):
    members = await call("get_family_members")

    assert len(members) == 2
    quentin, uma = members
    assert quentin["full_name"] == "Quentin Tarantino"
    assert quentin["first_name"] == "Quentin"
    assert quentin["last_name"] == "Tarantino"
    assert quentin["apple_id"] == "quentin@me.com"
    assert quentin["age_classification"] == "ADULT"
    assert quentin["has_parental_privileges"] is True
    assert quentin["has_share_purchases_enabled"] is True
    assert "photo_base64" not in quentin and "photo_path" not in quentin
    assert uma["age_classification"] == "CHILD"
    assert uma["has_screen_time_enabled"] is True
    assert uma["has_ask_to_buy_enabled"] is True
    assert uma["has_share_my_location_enabled"] is False


async def test_get_family_members_empty(call, account):
    account.member_data = []
    assert await call("get_family_members") == []


async def test_family_photos_as_base64(call, account):
    members = await call("get_family_members", include_photos=True)

    assert base64.b64decode(members[0]["photo_base64"]) == PHOTO_BYTES
    assert members[0]["photo_content_type"] == "image/jpeg"


async def test_family_photos_saved_to_dir(call, account, tmp_path):
    members = await call("get_family_members", include_photos=True,
                         photo_dir=str(tmp_path))

    for member in members:
        path = Path(member["photo_path"])
        assert path.parent == tmp_path
        assert path.read_bytes() == PHOTO_BYTES
        assert "photo_base64" not in member


async def test_family_photo_failure_is_omitted(call, account):
    account.photo_response = PyiCloudAPIResponseException("no photo", code=404)

    members = await call("get_family_members", include_photos=True)

    assert members[0]["full_name"] == "Quentin Tarantino"
    assert "photo_base64" not in members[0]
    assert "photo_path" not in members[0]


async def test_get_family_members_error_is_reported(call, account):
    account.family_error = PyiCloudAPIResponseException("service down", code=500)

    with pytest.raises(ToolCallError, match="Could not read the family members"):
        await call("get_family_members")
