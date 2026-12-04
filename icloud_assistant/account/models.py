"""Convert pyicloud's Account objects to the plain-JSON shapes the tools return.

pyicloud's AccountService hands back an AccountStorage (with `.usage` and
`.usages_by_media`), AccountDevice dicts whose keys are Apple's camelCase, and
FamilyMember objects with snake_case properties. These helpers flatten each of
them into plain dicts.
"""
from typing import Any, TypedDict

# The gateway reports plan sizes in binary units ('GIB', 'TIB'); Apple markets
# the same plans in decimal units, so show the names users know.
_UNIT_NAMES = {"B": "B", "KIB": "KB", "MIB": "MB", "GIB": "GB", "TIB": "TB"}


class MediaUsageDict(TypedDict):
    """One media type's share of the iCloud storage."""

    key: str | None
    label: str | None
    usage_in_bytes: int | None
    color: str | None


class StorageDict(TypedDict):
    """The account's iCloud storage, as get_storage_info returns it."""

    plan: str | None
    total_storage_in_bytes: int | None
    used_storage_in_bytes: int | None
    used_storage_in_percent: float | None
    available_storage_in_bytes: int | None
    available_storage_in_percent: float | None
    quota_almost_full: bool | None
    quota_over: bool | None
    quota_paid: bool | None
    usages_by_media: list[MediaUsageDict]


class DeviceDict(TypedDict):
    """A device on the Apple account, as get_account_devices returns it."""

    name: str | None
    model: str | None
    model_display_name: str | None
    serial_number: str | None
    udid: str | None
    imei: str | None
    os: str | None
    os_version: str | None


class FamilyMemberDict(TypedDict, total=False):
    """A Family Sharing member, as get_family_members returns it.

    The photo fields only appear when photos are requested and one could be
    fetched for that member.
    """

    full_name: str | None
    first_name: str | None
    last_name: str | None
    apple_id: str | None
    age_classification: Any
    has_parental_privileges: Any
    has_screen_time_enabled: Any
    has_ask_to_buy_enabled: Any
    has_share_purchases_enabled: Any
    has_share_my_location_enabled: Any
    photo_base64: str
    photo_content_type: str
    photo_path: str


def plan_name(summary_plan: Any, paid: Any) -> str | None:
    """A display name like 'iCloud+ 200 GB' from the gateway's plan-summary payload.

    Apple reports the plan size ('summary': {'limit': 200, 'limitUnits': 'GIB'})
    rather than a marketing name, so the name is derived from the size and the
    paid-quota flag: 'iCloud+ 200 GB' on a paid plan, 'iCloud 5 GB' on the free
    tier. Returns None when the size isn't reported and the plan isn't paid.
    """
    summary = summary_plan.get("summary") if isinstance(summary_plan, dict) else None
    summary = summary or {}
    limit, units = summary.get("limit"), summary.get("limitUnits")
    brand = "iCloud+" if paid else "iCloud"
    if limit and units:
        unit = _UNIT_NAMES.get(str(units).upper(), str(units))
        return f"{brand} {limit} {unit}"
    return brand if paid else None


def storage_to_dict(storage: Any, summary_plan: Any = None) -> StorageDict:
    """pyicloud's AccountStorage plus the plan-summary payload, to StorageDict."""
    usage = storage.usage
    total = usage.total_storage_in_bytes
    used = usage.used_storage_in_bytes
    available = usage.available_storage_in_bytes
    paid = usage.quota_paid
    return {
        "plan": plan_name(summary_plan, paid),
        "total_storage_in_bytes": total,
        "used_storage_in_bytes": used,
        "used_storage_in_percent": round(used * 100 / total, 2) if total else None,
        "available_storage_in_bytes": available,
        "available_storage_in_percent": (
            round(available * 100 / total, 2) if total else None
        ),
        "quota_almost_full": usage.quota_almost_full,
        "quota_over": usage.quota_over,
        "quota_paid": paid,
        "usages_by_media": [
            {
                "key": media.key,
                "label": media.label,
                "usage_in_bytes": media.usage_in_bytes,
                "color": media.color,
            }
            for media in storage.usages_by_media.values()
        ],
    }


def device_to_dict(device: Any) -> DeviceDict:
    """pyicloud's AccountDevice (a camelCase dict) to DeviceDict.

    Apple's 'osVersion' is one field like 'iOS;18.1' or 'OSX;15.3'; it is split
    here into 'os' and 'os_version'.
    """
    os_field = str(device.get("osVersion") or "")
    os_name, _, version = os_field.partition(";")
    return {
        "name": device.get("name"),
        "model": device.get("model"),
        "model_display_name": device.get("modelDisplayName"),
        "serial_number": device.get("serialNumber"),
        "udid": device.get("udid"),
        "imei": device.get("imei") or None,
        "os": os_name or None,
        "os_version": version or None,
    }


def member_to_dict(member: Any) -> FamilyMemberDict:
    """pyicloud's FamilyMember to FamilyMemberDict (without the photo fields)."""
    return {
        "full_name": member.full_name,
        "first_name": member.first_name,
        "last_name": member.last_name,
        "apple_id": member.apple_id,
        "age_classification": member.age_classification,
        "has_parental_privileges": member.has_parental_privileges,
        "has_screen_time_enabled": member.has_screen_time_enabled,
        "has_ask_to_buy_enabled": member.has_ask_to_buy_enabled,
        "has_share_purchases_enabled": member.has_share_purchases_enabled,
        "has_share_my_location_enabled": member.has_share_my_location_enabled,
    }
