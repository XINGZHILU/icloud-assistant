"""Account tools: the user's iCloud storage plan, account devices and family members."""
import base64
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field
from pyicloud.exceptions import PyiCloudAPIResponseException

from icloud_assistant.account.models import (
    DeviceDict,
    FamilyMemberDict,
    StorageDict,
    device_to_dict,
    member_to_dict,
    storage_to_dict,
)
from icloud_assistant.app import ToolError
from icloud_assistant.icloud import login


def _summary_plan_or_none(account: Any) -> Any:
    """The gateway's plan-summary payload, or None when it can't be fetched.

    The plan endpoint lives on a different gateway than the rest of the account
    API and isn't essential to the storage numbers, so its failures degrade to a
    null 'plan' instead of failing the whole tool.
    """
    try:
        return account.summary_plan
    except (PyiCloudAPIResponseException, KeyError, TypeError, ValueError):
        return None


def _safe_filename(name: str) -> str:
    """Letters, digits, '-' and '_' kept; everything else becomes '-'."""
    return "".join(c if (c.isalnum() or c in "-_") else "-" for c in name)


def _photo_fields(member: Any, photo_dir: str | None, index: int) -> dict[str, Any]:
    """One member's photo fields, best effort: {} when no photo can be fetched.

    FamilyMember.get_photo() returns a streamed HTTP response, so the photo is
    serialized either to base64 for inline return, or written under photo_dir.
    """
    try:
        response = member.get_photo()
        content = getattr(response, "content", None)
    except Exception:
        return {}
    if not content:
        return {}
    headers = getattr(response, "headers", None) or {}
    content_type = headers.get("Content-Type") or "image/jpeg"
    if photo_dir:
        extension = ".png" if "png" in content_type.lower() else ".jpg"
        name = getattr(member, "dsid", None) or f"member-{index}"
        try:
            directory = Path(photo_dir).expanduser()
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / f"{_safe_filename(str(name))}{extension}"
            target.write_bytes(content)
        except OSError:
            return {}
        return {"photo_path": str(target)}
    return {
        "photo_base64": base64.b64encode(content).decode("ascii"),
        "photo_content_type": content_type,
    }


def get_storage_info(
        refresh: Annotated[bool, Field(
            description=(
                "Pass true to fetch fresh numbers from Apple instead of the values "
                "cached since the session started."
            ),
        )] = False,
) -> StorageDict:
    """Read the user's iCloud storage plan and usage.

    Returns 'plan' (a name like 'iCloud+ 200 GB', or 'iCloud 5 GB' on the free
    tier — derived from Apple's reported size because Apple doesn't publish a
    plan name; null when Apple's plan lookup is unavailable),
    'total_storage_in_bytes', 'used_storage_in_bytes',
    'available_storage_in_bytes', 'used_storage_in_percent' and
    'available_storage_in_percent', the quota flags 'quota_almost_full',
    'quota_over' and 'quota_paid' (true on a paid iCloud+ plan), and
    'usages_by_media': one entry per storage category with 'key' (e.g.
    'photos', 'backup', 'docs', 'mail'), a display 'label', 'usage_in_bytes'
    and the 'color' Apple uses for that category. Read-only: the storage plan
    can't be changed here.
    """
    account = login().account
    try:
        storage = account.refresh_storage() if refresh else account.storage
        return storage_to_dict(storage, _summary_plan_or_none(account))
    except (PyiCloudAPIResponseException, KeyError, TypeError, ValueError) as error:
        raise ToolError(f"Could not read the iCloud storage info: {error}")


def get_account_devices() -> list[DeviceDict]:
    """List the devices signed in to the user's Apple account.

    These are the devices trusted on the Apple account itself — the list in
    iCloud settings — not Find My locations. Returns each device's 'name',
    'model' (Apple's internal identifier, e.g. 'iPhone12,1'),
    'model_display_name' (the marketing name, e.g. 'iPhone 11'),
    'serial_number', 'udid', 'imei' (null when the device has none, e.g. a
    Mac), and its operating system as 'os' (e.g. 'iOS', 'OSX') plus
    'os_version' (e.g. '18.1'). An empty list means none were reported.
    Read-only.
    """
    try:
        return [device_to_dict(device) for device in login().account.devices]
    except PyiCloudAPIResponseException as error:
        raise ToolError(f"Could not read the account's devices: {error}")


def get_family_members(
        include_photos: Annotated[bool, Field(
            description=(
                "Pass true to also fetch each member's profile photo. With "
                "photo_dir the photo is saved to a file there and its path comes "
                "back in 'photo_path'; without photo_dir it comes back as base64 "
                "in 'photo_base64' with its 'photo_content_type'. Members whose "
                "photo can't be fetched simply have no photo fields."
            ),
        )] = False,
        photo_dir: Annotated[str | None, Field(
            description=(
                "Folder to save member photos into when include_photos is true; "
                "it is created if missing. Pass null to get the photos as base64 "
                "instead. Ignored when include_photos is false."
            ),
        )] = None,
) -> list[FamilyMemberDict]:
    """List the members of the user's iCloud Family Sharing group.

    Returns each member's 'full_name', 'first_name', 'last_name', 'apple_id',
    'age_classification' ('ADULT', 'CHILD', ...), and the sharing flags
    'has_parental_privileges' (true for organizers/parents),
    'has_screen_time_enabled', 'has_ask_to_buy_enabled',
    'has_share_purchases_enabled' and 'has_share_my_location_enabled'. An
    account that isn't in a family returns an empty list. Photos are only
    fetched when include_photos is true. Read-only: membership and parental
    controls can't be changed here.
    """
    try:
        members = login().account.family
    except PyiCloudAPIResponseException as error:
        raise ToolError(f"Could not read the family members: {error}")
    result = []
    for index, member in enumerate(members):
        item: FamilyMemberDict = member_to_dict(member)
        if include_photos:
            item.update(_photo_fields(member, photo_dir, index))
        result.append(item)
    return result


TOOLS = (get_storage_info, get_account_devices, get_family_members,)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
