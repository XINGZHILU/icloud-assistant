"""The iCloud Calendar web service, through the shared pyicloud session.

The calendar uses the same trusted session as the reminder and note tools: sign in
once with `icloud-assistant-signin` (or `python -m icloud_assistant.icloud`).
"""
from typing import Any

from pyicloud.services.calendar import CalendarService

from icloud_assistant.icloud import login


def get_calendar_service() -> CalendarService:
    """The signed-in Calendar service."""
    return login().calendar


def _payload_alarms(event_dict: dict[str, Any]) -> list[dict]:
    """The payload's Alarm array, matching the event's 'alarms' field.

    The event dict holds AppleAlarm dicts; a bare GUID string (the shape
    pyicloud's EventObject writes) is re-emitted as an alarm at the start time.
    """
    alarms = []
    for alarm in event_dict.get("alarms") or []:
        if isinstance(alarm, dict):
            alarms.append(alarm)
            continue
        alarms.append({
            "guid": str(alarm),
            "pGuid": str(event_dict.get("guid") or ""),
            "messageType": "message",
            "isLocationBased": False,
            "measurement": {
                "before": False, "weeks": 0, "days": 0,
                "hours": 0, "minutes": 0, "seconds": 0,
            },
        })
    return alarms


def _payload_invitees(event_dict: dict[str, Any]) -> list[dict]:
    """The payload's Invitee array: an ApplePayloadInvitee dict per invitee."""
    guid = str(event_dict.get("guid") or "")
    invitees = []
    for invitee in event_dict.get("invitees") or []:
        if isinstance(invitee, dict):
            email = str(invitee.get("email") or "")
            role = str(invitee.get("role") or "REQ-PARTICIPANT")
            status = str(invitee.get("inviteeStatus") or "NEEDS-ACTION")
        else:  # pyicloud's EventObject stores 'guid:email' strings
            email = str(invitee).rsplit(":", maxsplit=1)[-1]
            role, status = "REQ-PARTICIPANT", "NEEDS-ACTION"
        if not email:
            continue
        invitees.append({
            "guid": f"{guid}:{email}",
            "pGuid": guid,
            "role": role,
            "isOrganizer": False,
            "email": email,
            "inviteeStatus": status,
            "commonName": "",
            "isMe": False,
        })
    return invitees


def post_event(pguid: str, event_dict: dict[str, Any], *, etag: str | None = None) -> dict:
    """POST an Apple-format event dict to the calendar's refresh endpoint.

    pyicloud only models create and delete; updates send the full event dict back
    with `ifMatch` set to the event's etag, the same handshake remove_event uses.
    The payload's Alarm and Invitee arrays mirror the event dict's 'alarms' and
    'invitees' fields, so alerts and attendees survive create and edit alike.
    """
    service = get_calendar_service()
    data = {
        "Event": event_dict,
        "Invitee": _payload_invitees(event_dict),
        "Alarm": _payload_alarms(event_dict),
        "ClientState": {
            "Collection": [{"guid": pguid, "ctag": service.get_ctag(pguid)}],
        },
    }
    params = service.default_params
    if etag:
        params["ifMatch"] = etag
    req = service.session.post(
        f"{service._calendar_refresh_url}/{pguid}/{event_dict['guid']}",
        params=params,
        json=data,
    )
    return req.json()
