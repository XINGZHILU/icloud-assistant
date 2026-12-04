"""Devices (Find My) tools, called through MCP against a fake Find My service."""
from types import SimpleNamespace

import pytest
from pyicloud.exceptions import PyiCloudServiceUnavailable

import icloud_assistant.devices.tools as devices_tools
from conftest import ToolCallError

pytestmark = pytest.mark.anyio


class FakeDevice:
    """An in-memory stand-in for pyicloud's AppleDevice."""

    def __init__(self, **content):
        self._content = content
        self.sound_calls: list[str] = []
        self.message_calls: list[dict] = []
        self.lost_calls: list[dict] = []

    @property
    def data(self):
        return self._content

    @property
    def name(self):
        return self._content.get("name", "")

    @property
    def model(self):
        return self._content.get("deviceModel", "")

    @property
    def model_name(self):
        return self._content.get("deviceDisplayName", "")

    @property
    def device_type(self):
        return self._content.get("deviceClass", "")

    @property
    def location(self):
        if not self.location_available:
            return None
        return self._content.get("location")

    def status(self, additional=None):
        fields = ["batteryLevel", "deviceDisplayName", "deviceStatus", "name"]
        fields += additional or []
        return {field: self._content.get(field) for field in fields}

    @property
    def location_available(self):
        return (
            self._content.get("features", {}).get("LOC", False)
            and self._content.get("location") is not None
        )

    @property
    def sound_available(self):
        return self._content.get("features", {}).get("SND", False)

    @property
    def messaging_available(self):
        return self._content.get("features", {}).get("MSG", False)

    @property
    def lost_mode_available(self):
        return self._content.get("lostModeCapable", False)

    def play_sound(self, subject="Find My iPhone Alert"):
        if not self.sound_available:
            raise PyiCloudServiceUnavailable("Sound is not available for this device")
        self.sound_calls.append(subject)

    def display_message(self, subject="Find My iPhone Alert", message="This is a note",
                        sounds=False, vibrate=False, strobe=False):
        if not self.messaging_available:
            raise PyiCloudServiceUnavailable("Messaging is not available for this device")
        self.message_calls.append({
            "subject": subject, "message": message,
            "sounds": sounds, "vibrate": vibrate, "strobe": strobe,
        })

    def lost_device(self, number, text="This device has been lost. Please call me.",
                    newpasscode=""):
        if not self.lost_mode_available:
            raise PyiCloudServiceUnavailable("Lost mode is not available for this device")
        self.lost_calls.append({
            "number": number, "text": text, "newpasscode": newpasscode,
        })


class FakeDevices:
    """An in-memory stand-in for pyicloud's FindMyiPhoneServiceManager."""

    def __init__(self, devices=()):
        self._devices = {device.data["id"]: device for device in devices}
        self.refreshes = 0

    @property
    def devices(self):
        return dict(self._devices)

    def refresh(self, locate=True):
        self.refreshes += 1


LOCATION = {
    "latitude": 51.5,
    "longitude": -0.12,
    "timeStamp": 1_800_000_000_000,  # milliseconds since the epoch, as Find My sends it
    "horizontalAccuracy": 25,
    "positionType": "GPS",
}


@pytest.fixture
def find_my(monkeypatch):
    """Fake Find My, wired in wherever the tools call login()."""
    fake = FakeDevices([
        FakeDevice(
            id="dev-iphone", name="Xingzhi's iPhone",
            deviceModel="iPhone17,2", deviceDisplayName="iPhone 16 Pro",
            deviceClass="iPhone", batteryLevel=0.62, batteryStatus="NotCharging",
            deviceStatus="200", lostModeCapable=True,
            features={"LOC": True, "SND": True, "MSG": True},
            location=dict(LOCATION),
        ),
        FakeDevice(
            id="dev-mac", name="Studio Mac",
            deviceModel="Mac15,3", deviceDisplayName="MacBook Pro",
            deviceClass="MacBook", batteryLevel=None, batteryStatus=None,
            deviceStatus="200", lostModeCapable=False,
            features={"LOC": True, "SND": False, "MSG": False},
            location=None,
        ),
    ])
    api = SimpleNamespace(devices=fake)
    monkeypatch.setattr(devices_tools, "login", lambda: api)
    return fake


# --- get_devices ---------------------------------------------------------------

async def test_get_devices_lists_every_device(call, find_my):
    devices = await call("get_devices")

    by_id = {d["id"]: d for d in devices}
    assert set(by_id) == {"dev-iphone", "dev-mac"}

    iphone = by_id["dev-iphone"]
    assert iphone["name"] == "Xingzhi's iPhone"
    assert iphone["model"] == "iPhone17,2"
    assert iphone["model_name"] == "iPhone 16 Pro"
    assert iphone["device_type"] == "iPhone"
    assert iphone["battery_level"] == 0.62
    assert iphone["battery_status"] == "NotCharging"
    assert iphone["location"]["latitude"] == 51.5
    assert iphone["location"]["longitude"] == -0.12
    assert iphone["location"]["timestamp"] is not None
    assert iphone["location_available"] is True
    assert iphone["sound_available"] is True
    assert iphone["messaging_available"] is True
    assert iphone["lost_mode_available"] is True
    assert find_my.refreshes == 0


async def test_get_devices_marks_unsupported_actions(call, find_my):
    devices = await call("get_devices")

    mac = {d["id"]: d for d in devices}["dev-mac"]
    assert mac["location"] is None
    assert mac["location_available"] is False
    assert mac["sound_available"] is False
    assert mac["messaging_available"] is False
    assert mac["lost_mode_available"] is False


async def test_get_devices_refresh_asks_for_fresh_positions(call, find_my):
    await call("get_devices", refresh=True)

    assert find_my.refreshes == 1


# --- play_sound_on_device --------------------------------------------------------

async def test_play_sound_rings_the_device(call, find_my):
    result = await call("play_sound_on_device", device_id="dev-iphone")

    assert result == {"id": "dev-iphone", "name": "Xingzhi's iPhone", "played": True}
    assert find_my.devices["dev-iphone"].sound_calls == ["Find My iPhone Alert"]


async def test_play_sound_fails_helpfully_when_unsupported(call, find_my):
    with pytest.raises(ToolCallError, match="can't play a sound"):
        await call("play_sound_on_device", device_id="dev-mac")

    assert find_my.devices["dev-mac"].sound_calls == []


# --- display_message_on_device ---------------------------------------------------

async def test_display_message(call, find_my):
    result = await call("display_message_on_device", device_id="dev-iphone",
                        message="Found it! Please call home", play_sound=True)

    assert result == {"id": "dev-iphone", "name": "Xingzhi's iPhone", "displayed": True}
    assert find_my.devices["dev-iphone"].message_calls == [{
        "subject": "Find My iPhone Alert",
        "message": "Found it! Please call home",
        "sounds": True, "vibrate": False, "strobe": False,
    }]


async def test_display_message_fails_helpfully_when_unsupported(call, find_my):
    with pytest.raises(ToolCallError, match="can't show messages"):
        await call("display_message_on_device", device_id="dev-mac", message="hi")

    assert find_my.devices["dev-mac"].message_calls == []


# --- enable_lost_mode ------------------------------------------------------------

async def test_enable_lost_mode(call, find_my):
    result = await call("enable_lost_mode", device_id="dev-iphone",
                        phone_number="+1 555 0100", passcode="123456")

    assert result == {"id": "dev-iphone", "name": "Xingzhi's iPhone", "lost_mode": True}
    assert find_my.devices["dev-iphone"].lost_calls == [{
        "number": "+1 555 0100",
        "text": "This device has been lost. Please call me.",
        "newpasscode": "123456",
    }]


async def test_enable_lost_mode_fails_helpfully_when_unsupported(call, find_my):
    with pytest.raises(ToolCallError, match="lost mode"):
        await call("enable_lost_mode", device_id="dev-mac")

    assert find_my.devices["dev-mac"].lost_calls == []


# --- unknown devices ---------------------------------------------------------------

@pytest.mark.parametrize("tool, extra", [
    ("play_sound_on_device", {}),
    ("display_message_on_device", {"message": "hi"}),
    ("enable_lost_mode", {}),
])
async def test_unknown_device_points_to_get_devices(call, find_my, tool, extra):
    with pytest.raises(ToolCallError, match="get_devices"):
        await call(tool, device_id="dev-nope", **extra)
