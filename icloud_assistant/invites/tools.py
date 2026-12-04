"""Apple Invites tools: the user's iCloud event invitations, through pyicloud."""
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pydantic import Field
from pyicloud.services.invites import (
    Event,
    EventNotFound,
    EventPlace,
    EventTime,
    InvitesAuthError,
    InvitesCreationError,
    InvitesEntitlementError,
    InvitesError,
    InvitesInvitationError,
    InvitesRateLimited,
    InvitesZoneNotFoundError,
    RsvpStatus,
)
from tzlocal import get_localzone_name

from icloud_assistant.app import ToolError
from icloud_assistant.icloud import login
from icloud_assistant.invites.events import (
    EventDict,
    InvitationDict,
    ResolvedShareDict,
    RsvpDict,
    event_to_dict,
    invitation_to_dict,
    resolved_share_to_dict,
    rsvp_to_dict,
)

EventId = Annotated[str, Field(
    description=(
        "ID of the invite event, exactly as it appears in the 'id' field of "
        "get_invite_events, get_invite_event or create_invite_event. This is "
        "the event's UUID, not its title."
    ),
)]
InviteLink = Annotated[str, Field(
    description=(
        "An Apple Invites link such as 'https://www.icloud.com/invites/AbCdEf', "
        "or just the invite code at the end of one."
    ),
)]


def _invites_error(error: InvitesError) -> ToolError:
    """Turn a pyicloud Invites failure into a message the agent can pass on."""
    if isinstance(error, EventNotFound):
        return ToolError(
            f"Invite event not found ({error}). Call get_invite_events for the "
            "list of event IDs."
        )
    if isinstance(error, InvitesRateLimited):
        hint = (
            f" Wait {int(error.retry_after)} seconds and retry."
            if error.retry_after else " Try again shortly."
        )
        return ToolError(f"Apple Invites is rate limiting requests.{hint}")
    if isinstance(error, InvitesAuthError):
        return ToolError(
            "Apple rejected the iCloud session for Invites. Ask the user to run "
            "`icloud-assistant-signin` (or `python -m icloud_assistant.icloud`) "
            "in a terminal on this computer, then try again."
        )
    if isinstance(error, InvitesEntitlementError):
        return ToolError(
            "This iCloud account isn't allowed to create or edit Invites events "
            f"({error}). Apple gates event editing behind a subscription feature."
        )
    if isinstance(error, InvitesCreationError):
        cleanup = {
            True: "its partial data was cleaned up",
            False: "its partial data may have been left behind in iCloud",
        }.get(error.cleanup_succeeded, "whether partial data was left is unknown")
        return ToolError(
            f"Creating the invite event failed and {cleanup} "
            f"({error.__cause__ or error})."
        )
    if isinstance(error, InvitesInvitationError):
        return ToolError(
            f"Creating the invite link couldn't be confirmed: {error} "
            "Check the event with get_invite_event before retrying."
        )
    if isinstance(error, InvitesZoneNotFoundError):
        return ToolError(
            f"The invite event's data no longer exists on iCloud ({error}); "
            "it may have been deleted."
        )
    return ToolError(f"Apple Invites error: {error}")


def _aware(dt: datetime) -> datetime:
    """A comparable instant: naive times are read in the server's local zone."""
    if dt.tzinfo is not None:
        return dt
    return dt.replace(tzinfo=ZoneInfo(get_localzone_name()))


def _get_event(service, event_id: str) -> Event:
    """One fully-hydrated invite event, or a ToolError naming where to look."""
    try:
        return service.event(event_id)
    except InvitesError as error:
        raise _invites_error(error) from error


def _short_guid(invite_link: str) -> str:
    """The invite code at the end of an Apple Invites link (or the code itself)."""
    text = invite_link.strip().rstrip("/")
    if not text:
        raise ToolError(
            "Pass an Apple Invites link such as "
            "'https://www.icloud.com/invites/<code>' or the invite code itself."
        )
    parsed = urlparse(text)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        guid = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    else:
        guid = text.rsplit("/", 1)[-1]
    if not guid:
        raise ToolError(
            f"Couldn't find an invite code in '{invite_link}'. Pass the full "
            "invite link or just its code."
        )
    return guid


def get_invite_events() -> list[EventDict]:
    """List the user's Apple Invites events — the ones they host and ones they were invited to.

    Returns one dict per event with its id (needed by get_invite_event,
    rsvp_invite, publish_invite_event, create_invite_link and
    cancel_invite_event), title, start/end in ISO 8601, place, scope
    ('private' means the user hosts it, 'shared' means they were invited),
    status ('draft', 'published' or 'cancelled'), and the event's other flags.
    This view doesn't include the guest list or invite link — call
    get_invite_event with an id for those. An empty list means the user has
    no invite events.
    """
    try:
        events = login().invites.events()
    except InvitesError as error:
        raise _invites_error(error) from error
    return [event_to_dict(event) for event in events]


def get_invite_event(
        event_id: EventId,
        include_images: Annotated[bool, Field(
            description=(
                "True to check whether each guest attached an image to their "
                "RSVP. The image itself is binary and can't be returned through "
                "this tool; the guest's 'image' field then says so instead of "
                "being null."
            ),
        )] = False,
) -> EventDict:
    """Read one Apple Invites event's full details, including guest responses.

    Get the event's id from get_invite_events. Returns every event field plus
    'invite_url' (the public share link, if the event has one), 'participants'
    (everyone on the invite, including the host, with their acceptance status),
    'link_invites' (guests invited through one-time links) and 'guests' (each
    guest's RSVP: name, status — 'going', 'maybe', 'not_going' or
    'no_response' — message and plus-ones). Fails if no event has that id.
    """
    service = login().invites
    event = _get_event(service, event_id)
    try:
        guests = service.rsvps(event)
    except InvitesError:
        guests = list(event.rsvps)
    result = event_to_dict(event, rsvps=guests)
    if include_images:
        for rsvp_dict, rsvp in zip(result["guests"], guests):
            if not rsvp.image_download_url:
                continue
            try:
                data = service.rsvp_image(rsvp)
            except InvitesError as error:
                raise _invites_error(error) from error
            if data is not None:
                rsvp_dict["image"] = (
                    f"{len(data)} bytes of image data attached; binary images "
                    "can't be returned through this tool"
                )
    return result


def preview_invite_link(invite_link: InviteLink) -> ResolvedShareDict:
    """Preview an Apple Invites link without accepting it.

    Pass a link the user received, such as 'https://www.icloud.com/invites/AbCdEf',
    or just the invite code at its end. Returns the event's id, the host's name
    and email, the user's own participation status ('INVITED', 'ACCEPTED', ...)
    and the participant list — the preview Apple shows before joining, with no
    event title or time. Nothing is joined or sent: use accept_invite_link to
    actually accept. Fails if the link is invalid or expired.
    """
    try:
        resolved = login().invites.resolve(_short_guid(invite_link))
    except InvitesError as error:
        raise _invites_error(error) from error
    return resolved_share_to_dict(resolved)


def accept_invite_link(invite_link: InviteLink) -> EventDict:
    """Accept an Apple Invites link and join the event.

    This really RSVPs the user onto the event: the host can see they accepted,
    and the event then shows in get_invite_events with scope 'shared'. Confirm
    with the user first — use preview_invite_link for a no-commitment look.
    Afterwards call rsvp_invite on the returned event's id to set 'going',
    'maybe' or 'not_going'. Returns the joined event's details. Fails if the
    link is invalid or expired.
    """
    try:
        event = login().invites.accept(_short_guid(invite_link))
    except InvitesError as error:
        raise _invites_error(error) from error
    return event_to_dict(event)


def rsvp_invite(
        event_id: EventId,
        status: Annotated[Literal["going", "maybe", "not_going", "no_response"], Field(
            description=(
                "The user's response: 'going', 'maybe', 'not_going', or "
                "'no_response' to clear a previous response."
            ),
        )],
        display_name: Annotated[str | None, Field(
            description="The display name on the RSVP. Pass null to keep the current one.",
        )] = None,
        message: Annotated[str | None, Field(
            description="A note to the host attached to the RSVP. Pass null for none.",
        )] = None,
        additional_adults: Annotated[int, Field(
            description="Extra adults the user is bringing (plus-ones). Ignored when status is 'not_going'.",
        )] = 0,
        additional_kids: Annotated[int, Field(
            description="Extra children the user is bringing. Ignored when status is 'not_going'.",
        )] = 0,
) -> RsvpDict:
    """Send or update the user's RSVP for an Apple Invites event.

    Get the event's id from get_invite_events. Works both for events the user
    hosts and ones they were invited to. This writes to the real invite and is
    visible to the host, so confirm the response with the user first. Returns
    the saved RSVP: name, status, message and plus-ones. Fails if no event has
    that id or the user isn't a participant on it.
    """
    service = login().invites
    event = _get_event(service, event_id)
    try:
        rsvp = service.rsvp(
            event,
            RsvpStatus[status.upper()],
            name=display_name,
            message=message,
            plus_one_adults=additional_adults,
            plus_one_kids=additional_kids,
        )
    except InvitesError as error:
        raise _invites_error(error) from error
    return rsvp_to_dict(rsvp)


def create_invite_event(
        title: Annotated[str, Field(
            description="The event's title as it appears on the invite, for example 'Birthday dinner'.",
        )],
        start: Annotated[datetime, Field(
            description=(
                "When the event starts, as an ISO 8601 date-time such as "
                "'2026-12-10T19:00:00+00:00'. A time without a UTC offset is "
                "read in the server's local time zone."
            ),
        )],
        end: Annotated[datetime | None, Field(
            description=(
                "When the event ends, as an ISO 8601 date-time later than start. "
                "Pass null for no end time, or use open_ended for an event with "
                "no fixed finish."
            ),
        )] = None,
        all_day: Annotated[bool, Field(
            description="True for an all-day event.",
        )] = False,
        open_ended: Annotated[bool, Field(
            description="True for an event with no fixed finish time; end must then be null.",
        )] = False,
        description: Annotated[str, Field(
            description="Notes shown on the invite card. Empty for none.",
        )] = "",
        location: Annotated[str, Field(
            description="Name of the venue, such as 'Joe's Diner'. Empty for no place.",
        )] = "",
        address: Annotated[str, Field(
            description="Street address or area line shown under the venue name. Empty for none.",
        )] = "",
        city: Annotated[str | None, Field(
            description="City of the event, such as 'London'. Null if unknown.",
        )] = None,
        time_zone: Annotated[str | None, Field(
            description=(
                "IANA time zone for the place, such as 'Europe/London'. "
                "Null to leave it unset."
            ),
        )] = None,
        latitude: Annotated[float | None, Field(
            description="Latitude of the venue. Null to leave it unset.",
        )] = None,
        longitude: Annotated[float | None, Field(
            description="Longitude of the venue. Null to leave it unset.",
        )] = None,
        place_url: Annotated[str | None, Field(
            description="A maps or website link for the venue. Null for none.",
        )] = None,
        max_attendees: Annotated[int | None, Field(
            description="Cap on total attendees (at least 1). Null for no cap.",
        )] = None,
        max_additional_guests_per_rsvp: Annotated[int, Field(
            description="How many plus-ones each guest may bring.",
        )] = 0,
        is_private: Annotated[bool, Field(
            description="True for a private invite, where only the host sees the guest list.",
        )] = False,
) -> EventDict:
    """Create a new Apple Invites event as an unpublished draft.

    Only title and start are required. This writes to the user's real iCloud
    account, so confirm the details with them first if anything is unclear.
    The event is created as a draft: guests can't see it and links don't work
    until publish_invite_event is called on the returned id. Returns the new
    event's details, including its id. Fails if the account isn't allowed to
    create Invites events or the times are invalid.
    """
    if end is not None and open_ended:
        raise ToolError("An open-ended event can't have an end time.")
    if end is not None and _aware(end) < _aware(start):
        raise ToolError("end must not be earlier than start.")

    place = None
    if any(
        value not in (None, "")
        for value in (location, address, city, time_zone, place_url)
    ) or latitude is not None or longitude is not None:
        place = EventPlace(
            title=location or None,
            subtitle=address or None,
            city=city,
            time_zone_identifier=time_zone,
            latitude=latitude,
            longitude=longitude,
            url=place_url,
        )
    time = EventTime(
        start=_aware(start),
        end=_aware(end) if end is not None else None,
        is_all_day=all_day,
        is_open_ended=open_ended,
    )
    try:
        event = login().invites.create_event(
            title,
            time,
            place=place,
            notes=description,
            max_attendees=max_attendees,
            max_additional_guests_per_rsvp=max_additional_guests_per_rsvp,
            is_private=is_private,
        )
    except InvitesError as error:
        raise _invites_error(error) from error
    except ValueError as error:
        raise ToolError(str(error)) from error
    return event_to_dict(event)


def publish_invite_event(event_id: EventId) -> EventDict:
    """Publish a draft Apple Invites event so guests can see it and links work.

    Get the event's id from get_invite_events or create_invite_event. Only
    events the user hosts (scope 'private') can be published. Publishing makes
    the invite live, so confirm with the user first. Returns the published
    event's details. Fails if no event has that id, it's an event the user was
    invited to rather than hosts, or its share can't be read.
    """
    service = login().invites
    event = _get_event(service, event_id)
    try:
        published = service.publish(event)
    except InvitesError as error:
        raise _invites_error(error) from error
    return event_to_dict(published)


def create_invite_link(
        event_id: EventId,
        emails: Annotated[list[str] | None, Field(
            description=(
                "Email address(es) to attach to the invitation for the guest, "
                "for example ['sam@example.com']. At least one of emails or "
                "phone_numbers is required."
            ),
        )] = None,
        phone_numbers: Annotated[list[str] | None, Field(
            description=(
                "Phone number(s) for the guest in international E.164 form, "
                "such as '+14155550123'. At least one of emails or "
                "phone_numbers is required."
            ),
        )] = None,
        guest_name: Annotated[str, Field(
            description="The guest's display name on the invitation. Empty for none.",
        )] = "",
) -> InvitationDict:
    """Create a shareable one-time invite link for an event the user hosts.

    Get the event's id from get_invite_events or create_invite_event, and pass
    at least one email address or phone number for the guest — they're stored
    as invitation metadata, not looked up against accounts. This writes to the
    real event, and Apple may notify the contact, so confirm with the user
    first. Returns 'url' — a sensitive one-time bearer link meant for that
    guest alone — plus the attached name, emails and phones. Only works for
    events the user hosts (scope 'private'); for the event's general share
    link, read 'invite_url' from get_invite_event instead.
    """
    service = login().invites
    event = _get_event(service, event_id)
    try:
        invitation = service.invite_via_link(
            event,
            emails=emails or (),
            phone_numbers=phone_numbers or (),
            name=guest_name,
        )
    except InvitesError as error:
        raise _invites_error(error) from error
    except ValueError as error:
        raise ToolError(str(error)) from error
    return invitation_to_dict(invitation)


def cancel_invite_event(event_id: EventId) -> EventDict:
    """Cancel an Apple Invites event the user hosts.

    Get the event's id from get_invite_events. Cancelling marks the event
    cancelled on its invite — the share is updated too, so guests see it as
    withdrawn and Apple may notify them. Always confirm with the user which
    event to cancel before calling. Cancelling is not deletion: it's a
    reversible flag the host can switch back in the Invites app, and the event
    keeps its data. Returns the cancelled event's details. Fails if no event
    has that id.
    """
    service = login().invites
    event = _get_event(service, event_id)
    try:
        cancelled = service.cancel(event)
    except InvitesError as error:
        raise _invites_error(error) from error
    return event_to_dict(cancelled)


TOOLS = (
    get_invite_events,
    get_invite_event,
    preview_invite_link,
    accept_invite_link,
    rsvp_invite,
    create_invite_event,
    publish_invite_event,
    create_invite_link,
    cancel_invite_event,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
