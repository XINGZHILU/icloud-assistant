"""Plain-dict conversions for pyicloud's Invites models, so tools return JSON data."""
from typing import TypedDict

from pyicloud.services.invites import (
    Event,
    EventPlace,
    OneTimeLinkInvitation,
    ResolvedShare,
    Rsvp,
    RsvpStatus,
)


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _enum_value(value) -> str:
    """An enum's value, or the raw value as a string when it isn't an enum."""
    return str(getattr(value, "value", value))


def _full_name(given: str | None, family: str | None) -> str | None:
    name = " ".join(part for part in (given, family) if part)
    return name or None


class EventPlaceDict(TypedDict):
    title: str | None
    address: str | None
    city: str | None
    time_zone: str | None
    latitude: float | None
    longitude: float | None
    url: str | None


class ParticipantDict(TypedDict):
    id: str
    name: str | None
    email: str | None
    type: str
    status: str
    permission: str


class LinkGuestDict(TypedDict):
    id: str
    name: str
    emails: list[str]
    phones: list[str]


class RsvpDict(TypedDict):
    id: str
    name: str
    status: str
    message: str | None
    additional_adults: int
    additional_kids: int
    has_image: bool
    image: str | None


class EventDict(TypedDict):
    id: str
    scope: str
    title: str
    notes: str
    host: str
    status: str
    is_published: bool
    is_private: bool
    is_cancelled: bool
    block_new_rsvps: bool
    max_attendees: int | None
    max_additional_guests_per_rsvp: int
    start: str | None
    end: str | None
    is_all_day: bool
    is_open_ended: bool
    place: EventPlaceDict | None
    invite_url: str | None
    participants: list[ParticipantDict]
    link_invites: list[LinkGuestDict]
    guests: list[RsvpDict]
    created: str | None
    modified: str | None


class ResolvedShareDict(TypedDict):
    event_id: str
    invite_url: str
    host: str | None
    host_email: str | None
    your_status: str
    your_permission: str
    participants: list[ParticipantDict]


class InvitationDict(TypedDict):
    url: str
    participant_id: str
    name: str
    emails: list[str]
    phones: list[str]


def place_to_dict(place: EventPlace | None) -> EventPlaceDict | None:
    if place is None:
        return None
    return {
        "title": place.title,
        "address": place.subtitle,
        "city": place.city,
        "time_zone": place.time_zone_identifier,
        "latitude": place.latitude,
        "longitude": place.longitude,
        "url": place.url,
    }


def participant_to_dict(participant) -> ParticipantDict:
    return {
        "id": participant.participant_id,
        "name": _full_name(participant.given_name, participant.family_name),
        "email": participant.email,
        "type": _enum_value(participant.type),
        "status": _enum_value(participant.acceptance_status),
        "permission": participant.permission,
    }


def link_guest_to_dict(guest) -> LinkGuestDict:
    return {
        "id": guest.participant_id,
        "name": guest.name,
        "emails": list(guest.emails),
        "phones": list(guest.phone_numbers),
    }


def _status_name(status) -> str:
    if isinstance(status, RsvpStatus):
        return status.name.lower()
    return str(status)


def rsvp_to_dict(rsvp: Rsvp) -> RsvpDict:
    return {
        "id": rsvp.participant_id,
        "name": rsvp.name,
        "status": _status_name(rsvp.status),
        "message": rsvp.message,
        "additional_adults": rsvp.num_additional_adults,
        "additional_kids": rsvp.num_additional_kids,
        "has_image": bool(rsvp.image_download_url),
        "image": None,
    }


def event_to_dict(event: Event, rsvps: list[Rsvp] | None = None) -> EventDict:
    """An Invites event as one JSON dict, flattened for agents.

    ``rsvps`` overrides the event's own guest list, for callers that re-read it
    through InvitesService.rsvps(). ``scope`` is "private" when the user hosts
    the event and "shared" when they were invited to it. ``status`` is a
    convenience rollup of the flags: cancelled, published or draft.
    """
    time = event.time
    share = event.share
    if event.is_cancelled:
        status = "cancelled"
    elif event.is_published:
        status = "published"
    else:
        status = "draft"
    return {
        "id": event.event_id,
        "scope": _enum_value(event.scope),
        "title": event.title,
        "notes": event.notes,
        "host": event.host_display_name,
        "status": status,
        "is_published": event.is_published,
        "is_private": event.is_private,
        "is_cancelled": event.is_cancelled,
        "block_new_rsvps": event.block_new_rsvps,
        "max_attendees": event.max_attendees,
        "max_additional_guests_per_rsvp": event.max_additional_guests_per_rsvp,
        "start": _iso(time.start) if time else None,
        "end": _iso(time.end) if time else None,
        "is_all_day": bool(time and time.is_all_day),
        "is_open_ended": bool(time and time.is_open_ended),
        "place": place_to_dict(event.place),
        "invite_url": share.url if share is not None and share.short_guid else None,
        "participants": [
            participant_to_dict(p) for p in (share.participants if share else ())
        ],
        "link_invites": [
            link_guest_to_dict(g) for g in (share.one_time_links if share else ())
        ],
        "guests": [
            rsvp_to_dict(r) for r in (event.rsvps if rsvps is None else rsvps)
        ],
        "created": _iso(event.created_timestamp),
        "modified": _iso(event.modified_timestamp),
    }


def resolved_share_to_dict(resolved: ResolvedShare) -> ResolvedShareDict:
    """The no-commitment preview of an invite link, before it's accepted."""
    return {
        "event_id": resolved.event_id,
        "invite_url": resolved.share.url,
        "host": _full_name(resolved.owner_given_name, resolved.owner_family_name),
        "host_email": resolved.owner_email,
        "your_status": resolved.participant_status,
        "your_permission": resolved.participant_permission,
        "participants": [
            participant_to_dict(p) for p in resolved.share.participants
        ],
    }


def invitation_to_dict(invitation: OneTimeLinkInvitation) -> InvitationDict:
    return {
        "url": invitation.url,
        "participant_id": invitation.participant_id,
        "name": invitation.name,
        "emails": list(invitation.emails),
        "phones": list(invitation.phone_numbers),
    }
