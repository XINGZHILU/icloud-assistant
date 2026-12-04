"""Find My tools: locate the user's Apple devices and alert them, through pyicloud."""
from datetime import datetime, timezone
from typing import Annotated, TypedDict

from pydantic import Field
from pyicloud.exceptions import (
    PyiCloudAPIResponseException,
    PyiCloudNoDevicesException,
    PyiCloudServiceUnavailable,
)
from pyicloud.services.findmyiphone import AppleDevice, FindMyiPhoneServiceManager

from icloud_assistant.app import ToolError
from icloud_assistant.icloud import login

DeviceId = Annotated[str, Field(
    description=(
        "ID of one of the user's devices, exactly as it appears in the 'id' field "
        "of get_devices. This is not the device's display name."
    ),
)]


class LocationDict(TypedDict):
    latitude: float | None
    longitude: float | None
    timestamp: str | None
    horizontal_accuracy: float | None
    position_type: str | None


class DeviceDict(TypedDict):
    id: str | None
    name: str
    model: str
    model_name: str
    device_type: str
    location: LocationDict | None
    battery_level: float | None
    battery_status: str | None
    device_status: str | None
    location_available: bool
    sound_available: bool
    messaging_available: bool
    lost_mode_available: bool


def _service() -> FindMyiPhoneServiceManager:
    try:
        return login().devices
    except PyiCloudNoDevicesException:
        raise ToolError("Find My returned no devices for this iCloud account.")
    except PyiCloudServiceUnavailable as error:
        raise ToolError(f"Find My is not available on this iCloud account: {error}")
    except PyiCloudAPIResponseException as error:
        raise ToolError(f"Could not reach Find My: {error}")


def _get_device(service: FindMyiPhoneServiceManager, device_id: str) -> AppleDevice:
    device = service.devices.get(device_id)
    if device is None:
        raise ToolError(
            f"Device '{device_id}' not found. Call get_devices for the list of device IDs."
        )
    return device


def _location_to_dict(device: AppleDevice) -> LocationDict | None:
    if not device.location_available:
        return None
    location = device.location
    if not location:
        return None
    raw_ts = location.get("timeStamp")
    timestamp = None
    if isinstance(raw_ts, (int, float)):
        # Find My timestamps are milliseconds since the epoch.
        timestamp = datetime.fromtimestamp(raw_ts / 1000, tz=timezone.utc).isoformat()
    return {
        "latitude": location.get("latitude"),
        "longitude": location.get("longitude"),
        "timestamp": timestamp,
        "horizontal_accuracy": location.get("horizontalAccuracy"),
        "position_type": location.get("positionType"),
    }


def device_to_dict(device: AppleDevice) -> DeviceDict:
    """An AppleDevice as a plain JSON dict for the agent."""
    status = device.status(additional=["batteryStatus"])
    return {
        "id": device.data.get("id"),
        "name": device.name,
        "model": device.model,
        "model_name": device.model_name,
        "device_type": device.device_type,
        "location": _location_to_dict(device),
        "battery_level": status.get("batteryLevel"),
        "battery_status": status.get("batteryStatus"),
        "device_status": status.get("deviceStatus"),
        "location_available": bool(device.location_available),
        "sound_available": bool(device.sound_available),
        "messaging_available": bool(device.messaging_available),
        "lost_mode_available": bool(device.lost_mode_available),
    }


def get_devices(
        refresh: Annotated[bool, Field(
            description=(
                "True to ask Apple's servers for fresh device positions before "
                "answering. This contacts Apple and can take several seconds, "
                "so don't call it repeatedly in a short time — leave it false "
                "unless the user needs to know where a device is right now."
            ),
        )] = False,
) -> list[DeviceDict]:
    """List the user's Apple devices as iCloud Find My sees them.

    Returns each device's id, name, model, model_name (such as 'iPhone 15'),
    device_type (such as 'iPhone' or 'MacBook'), battery_level (0–1),
    battery_status, device_status, and which Find My actions it supports:
    location_available, sound_available, messaging_available and
    lost_mode_available. 'location' is the last position iCloud has cached,
    with latitude, longitude and the time it was recorded, or null when the
    device can't be located. Pass refresh=true to fetch fresh positions from
    Apple's servers. Use a device's 'id' from this list with
    play_sound_on_device, display_message_on_device and enable_lost_mode.
    Erasing a device is deliberately not available through these tools — only
    the user can do that themselves.
    """
    service = _service()
    if refresh:
        try:
            service.refresh()
        except (PyiCloudServiceUnavailable, PyiCloudAPIResponseException) as error:
            raise ToolError(f"Could not refresh device positions: {error}")
    return [device_to_dict(device) for device in service.devices.values()]


def play_sound_on_device(
        device_id: DeviceId,
        subject: Annotated[str, Field(
            description=(
                "The alert subject Find My shows while the sound plays. The "
                "default is fine unless the user asked for a different label."
            ),
        )] = "Find My iPhone Alert",
) -> dict:
    """Play a sound on one of the user's devices to help find it.

    The device rings out loud even when it is on silent, so anyone near it
    will hear it — this audibly affects a physical device, so confirm with the
    user which device to ring before calling. Get the id from get_devices and
    check its 'sound_available' flag first. Fails if the device can't play a
    sound or if no device has that id.
    """
    device = _get_device(_service(), device_id)
    if not device.sound_available:
        raise ToolError(
            f"'{device.name}' can't play a sound: Find My reports sound is not "
            "available for it. Check 'sound_available' in get_devices."
        )
    try:
        device.play_sound(subject=subject)
    except (PyiCloudServiceUnavailable, PyiCloudAPIResponseException) as error:
        raise ToolError(f"Could not play a sound on '{device.name}': {error}")
    return {"id": device_id, "name": device.name, "played": True}


def display_message_on_device(
        device_id: DeviceId,
        message: Annotated[str, Field(
            description=(
                "The text shown on the device's screen, for example "
                "'This iPad is lost — please call +1 555 123 4567'."
            ),
        )],
        subject: Annotated[str, Field(
            description="The alert title shown above the message. The default is usually right.",
        )] = "Find My iPhone Alert",
        play_sound: Annotated[bool, Field(
            description="True to also play the Find My alert sound on the device.",
        )] = False,
        vibrate: Annotated[bool, Field(
            description="True to make the device vibrate along with the message.",
        )] = False,
        strobe: Annotated[bool, Field(
            description="True to flash the device's LED with the message, if it has one.",
        )] = False,
) -> dict:
    """Show a message on the screen of one of the user's devices.

    The message pops up visibly on the device itself, so whoever is holding it
    will see it — this visibly affects a physical device, so confirm the exact
    wording with the user before calling. Set play_sound to make it ring too.
    Get the id from get_devices and check its 'messaging_available' flag first.
    Fails if the device can't show messages or if no device has that id.
    """
    device = _get_device(_service(), device_id)
    if not device.messaging_available:
        raise ToolError(
            f"'{device.name}' can't show messages: Find My reports messaging is not "
            "available for it. Check 'messaging_available' in get_devices."
        )
    try:
        device.display_message(
            subject=subject,
            message=message,
            sounds=play_sound,
            vibrate=vibrate,
            strobe=strobe,
        )
    except (PyiCloudServiceUnavailable, PyiCloudAPIResponseException) as error:
        raise ToolError(f"Could not show a message on '{device.name}': {error}")
    return {"id": device_id, "name": device.name, "displayed": True}


def enable_lost_mode(
        device_id: DeviceId,
        phone_number: Annotated[str, Field(
            description=(
                "Phone number shown on the locked device, which its finder can "
                "call without unlocking it, such as '+1 555 123 4567'. Pass an "
                "empty string to show no number."
            ),
        )] = "",
        message: Annotated[str, Field(
            description="The message shown on the device's lock screen while it is in lost mode.",
        )] = "This device has been lost. Please call me.",
        passcode: Annotated[str, Field(
            description=(
                "A new passcode to lock the device with. Leave empty to keep its "
                "existing passcode — only set one if the user asks, because they "
                "will need it to unlock the device afterwards."
            ),
        )] = "",
) -> dict:
    """Turn on lost mode on one of the user's devices.

    Lost mode locks the device, shows the message and a call button for
    phone_number on its lock screen until the owner unlocks it, and Find My
    starts tracking its location. This visibly locks a physical device and
    blocks whoever holds it, so confirm with the user first — it is meant for
    a device that is actually lost. Get the id from get_devices and check its
    'lost_mode_available' flag first. Fails if the device doesn't support lost
    mode or if no device has that id.
    """
    device = _get_device(_service(), device_id)
    if not device.lost_mode_available:
        raise ToolError(
            f"'{device.name}' doesn't support lost mode: Find My reports it is not "
            "available for it. Check 'lost_mode_available' in get_devices."
        )
    try:
        device.lost_device(number=phone_number, text=message, newpasscode=passcode)
    except (PyiCloudServiceUnavailable, PyiCloudAPIResponseException) as error:
        raise ToolError(f"Could not enable lost mode on '{device.name}': {error}")
    return {"id": device_id, "name": device.name, "lost_mode": True}


TOOLS = (get_devices, play_sound_on_device, display_message_on_device, enable_lost_mode,)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
