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


def post_event(pguid: str, event_dict: dict[str, Any], *, etag: str | None = None) -> dict:
    """POST an Apple-format event dict to the calendar's refresh endpoint.

    pyicloud only models create and delete; updates send the full event dict back
    with `ifMatch` set to the event's etag, the same handshake remove_event uses.
    """
    service = get_calendar_service()
    data = {
        "Event": event_dict,
        "Invitee": [],
        "Alarm": [],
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
