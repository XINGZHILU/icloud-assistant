"""Apple Invites tools, called through MCP against a fake pyicloud Invites service."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pyicloud.services.invites import (
    AcceptanceStatus,
    Event,
    EventNotFound,
    EventPlace,
    EventScope,
    EventShare,
    EventTime,
    InvitesApiError,
    InvitesRateLimited,
    OneTimeLinkInvitation,
    Participant,
    ParticipantType,
    ResolvedShare,
    Rsvp,
    RsvpStatus,
)

import icloud_assistant.invites.tools as invite_tools
from conftest import ToolCallError

pytestmark = pytest.mark.anyio

UTC = timezone.utc
START = datetime(2026, 12, 10, 19, tzinfo=UTC)
END = datetime(2026, 12, 10, 22, tzinfo=UTC)


class FakeInvitesService:
    """An in-memory stand-in for pyicloud's InvitesService."""

    def __init__(self):
        self.store: dict[str, Event] = {}
        self.rsvp_store: dict[str, list[Rsvp]] = {}
        self.resolved: dict[str, ResolvedShare] = {}
        self.created: list[dict] = []
        self.invitations: list[OneTimeLinkInvitation] = []
        self.rsvp_calls: list[tuple[str, RsvpStatus]] = []
        self.accepted: list[str] = []

    def add(self, event: Event, rsvps=()) -> Event:
        self.store[event.event_id] = event
        self.rsvp_store[event.event_id] = list(rsvps)
        return event

    def events(self):
        return list(self.store.values())

    def event(self, event_id):
        if event_id not in self.store:
            raise EventNotFound(event_id)
        return self.store[event_id]

    def rsvps(self, event):
        return list(self.rsvp_store.get(event.event_id, list(event.rsvps)))

    def rsvp_image(self, rsvp):
        return b"\x89PNG-fake" if rsvp.image_download_url else None

    def resolve(self, short_guid):
        if short_guid not in self.resolved:
            raise InvitesApiError("Share not found")
        return self.resolved[short_guid]

    def accept(self, short_guid):
        self.accepted.append(short_guid)
        return self.add(Event(
            event_id="EVT-JOINED", scope=EventScope.SHARED,
            title="Joined event", host_display_name="Host",
            is_published=True,
        ))

    def create_event(self, title, time, *, place=None, notes="", max_attendees=None,
                     max_additional_guests_per_rsvp=0, is_private=False):
        self.created.append({
            "title": title, "time": time, "place": place, "notes": notes,
            "max_attendees": max_attendees,
            "max_additional_guests_per_rsvp": max_additional_guests_per_rsvp,
            "is_private": is_private,
        })
        return self.add(Event(
            event_id=f"EVT-{len(self.store) + 1}", scope=EventScope.PRIVATE,
            title=title, time=time, place=place, notes=notes,
            max_attendees=max_attendees,
            max_additional_guests_per_rsvp=max_additional_guests_per_rsvp,
            is_private=is_private, record_change_tag="tag-1",
            share=EventShare(short_guid="NEWGUID", public_permission="NONE"),
        ))

    def publish(self, event, *, published=True):
        updated = event.model_copy(update={"is_published": published})
        self.store[event.event_id] = updated
        return updated

    def invite_via_link(self, event, *, emails=(), phone_numbers=(), name=""):
        if not emails and not phone_numbers:
            raise ValueError("At least one email address or phone number is required")
        if event.scope is not EventScope.PRIVATE:
            raise InvitesApiError("Only hosted events can receive guest invitations")
        invitation = OneTimeLinkInvitation(
            record_name=f"part-{len(self.invitations)}_otl",
            participant_id=f"part-{len(self.invitations)}",
            name=name, emails=tuple(emails), phone_numbers=tuple(phone_numbers),
            short_guid="ONE-TIME-GUID",
            record_change_tag="tag-1", share_record_change_tag="tag-2",
        )
        self.invitations.append(invitation)
        return invitation

    def rsvp(self, event, status, *, name=None, message=None,
             plus_one_adults=0, plus_one_kids=0):
        self.rsvp_calls.append((event.event_id, status))
        rsvp = Rsvp(
            record_name="me_rsvp", participant_id="me",
            name=name or "Me", status=status, message=message,
            num_additional_adults=plus_one_adults,
            num_additional_kids=plus_one_kids,
        )
        self.rsvp_store.setdefault(event.event_id, []).append(rsvp)
        return rsvp

    def cancel(self, event, *, cancelled=True):
        updated = event.model_copy(update={"is_cancelled": cancelled})
        self.store[event.event_id] = updated
        return updated


@pytest.fixture
def invites(monkeypatch) -> FakeInvitesService:
    """Fake iCloud Invites service, wired in wherever the tools call login()."""
    fake = FakeInvitesService()
    api = SimpleNamespace(invites=fake)
    monkeypatch.setattr(invite_tools, "login", lambda: api)
    return fake


def make_event(event_id="EVT-1", scope=EventScope.PRIVATE, **kwargs) -> Event:
    return Event(event_id=event_id, scope=scope, **kwargs)


def make_rsvp(participant_id="guest-1", name="Sam", status=RsvpStatus.GOING, **kw) -> Rsvp:
    return Rsvp(
        record_name=f"{participant_id}_rsvp", participant_id=participant_id,
        name=name, status=status, **kw,
    )


def make_share(**kwargs) -> EventShare:
    return EventShare(short_guid="SHAREGUID", public_permission="NONE", **kwargs)


# --- get_invite_events --------------------------------------------------------

async def test_list_events(call, invites):
    invites.add(make_event(
        title="Birthday dinner", host_display_name="Me",
        is_published=True,
        time=EventTime(start=START, end=END),
        place=EventPlace(title="Joe's Diner", city="London"),
    ))
    invites.add(make_event("EVT-2", title="Picnic", scope=EventScope.SHARED,
                           is_cancelled=True))

    events = await call("get_invite_events")

    assert len(events) == 2
    dinner, picnic = events
    assert dinner["id"] == "EVT-1"
    assert dinner["title"] == "Birthday dinner"
    assert dinner["status"] == "published"
    assert dinner["scope"] == "private"
    assert datetime.fromisoformat(dinner["start"]) == START
    assert datetime.fromisoformat(dinner["end"]) == END
    assert dinner["place"]["title"] == "Joe's Diner"
    assert dinner["place"]["city"] == "London"
    assert picnic["status"] == "cancelled"
    assert picnic["scope"] == "shared"


async def test_list_events_empty(call, invites):
    assert await call("get_invite_events") == []


# --- get_invite_event ---------------------------------------------------------

async def test_get_event_includes_guests_and_share(call, invites):
    share = make_share(participants=(
        Participant(
            participant_id="host-1", given_name="Ada", family_name="Lovelace",
            email="ada@example.com", type=ParticipantType.OWNER,
            acceptance_status=AcceptanceStatus.ACCEPTED, permission="READ_WRITE",
        ),
    ))
    invites.add(make_event(
        title="Party", is_published=True, share=share,
        time=EventTime(start=START),
    ), rsvps=[
        make_rsvp("guest-1", "Sam", RsvpStatus.GOING, message="See you!"),
        make_rsvp("guest-2", "Kim", RsvpStatus.MAYBE),
    ])

    event = await call("get_invite_event", event_id="EVT-1")

    assert event["title"] == "Party"
    assert event["invite_url"] == "https://www.icloud.com/invites/SHAREGUID"
    assert event["participants"][0]["name"] == "Ada Lovelace"
    assert event["participants"][0]["type"] == "OWNER"
    assert [(g["name"], g["status"]) for g in event["guests"]] == [
        ("Sam", "going"), ("Kim", "maybe"),
    ]
    assert event["guests"][0]["message"] == "See you!"
    assert all(g["image"] is None for g in event["guests"])


async def test_get_event_include_images_notes_binary(call, invites):
    invites.add(make_event(), rsvps=[
        make_rsvp("guest-1", "Sam", RsvpStatus.GOING,
                  image_download_url="https://assets.example/img"),
        make_rsvp("guest-2", "Kim", RsvpStatus.MAYBE),
    ])

    event = await call("get_invite_event", event_id="EVT-1", include_images=True)

    sam, kim = event["guests"]
    assert sam["has_image"] is True
    assert "can't be returned" in sam["image"]
    assert kim["has_image"] is False
    assert kim["image"] is None


async def test_get_event_unknown_id(call, invites):
    with pytest.raises(ToolCallError, match="get_invite_events"):
        await call("get_invite_event", event_id="EVT-nope")


# --- preview / accept invite links --------------------------------------------

async def test_preview_invite_link(call, invites):
    invites.resolved["CODE123"] = ResolvedShare(
        short_guid="CODE123", event_id="EVT-EXT",
        owner_given_name="Ada", owner_family_name="Lovelace",
        owner_email="ada@example.com",
        participant_status="INVITED", participant_type="USER",
        participant_permission="READ_ONLY",
        share=make_share(),
    )

    preview = await call(
        "preview_invite_link",
        invite_link="https://www.icloud.com/invites/CODE123",
    )

    assert preview["event_id"] == "EVT-EXT"
    assert preview["host"] == "Ada Lovelace"
    assert preview["host_email"] == "ada@example.com"
    assert preview["your_status"] == "INVITED"
    assert invites.accepted == []  # a preview never joins


async def test_accept_invite_link(call, invites):
    event = await call("accept_invite_link", invite_link="CODE123")

    assert invites.accepted == ["CODE123"]
    assert event["id"] == "EVT-JOINED"
    assert event["scope"] == "shared"


async def test_preview_bad_link(call, invites):
    with pytest.raises(ToolCallError, match="Apple Invites error"):
        await call("preview_invite_link", invite_link="https://www.icloud.com/invites/BOGUS")


# --- rsvp_invite --------------------------------------------------------------

async def test_rsvp_to_invited_event(call, invites):
    invites.add(make_event(scope=EventScope.SHARED, is_published=True))

    rsvp = await call("rsvp_invite", event_id="EVT-1", status="going",
                      message="Can't wait", additional_adults=1)

    assert invites.rsvp_calls == [("EVT-1", RsvpStatus.GOING)]
    assert rsvp["status"] == "going"
    assert rsvp["message"] == "Can't wait"
    assert rsvp["additional_adults"] == 1


async def test_rsvp_unknown_event(call, invites):
    with pytest.raises(ToolCallError, match="get_invite_events"):
        await call("rsvp_invite", event_id="EVT-nope", status="maybe")


# --- create / publish / cancel -------------------------------------------------

async def test_create_event_as_draft(call, invites):
    created = await call(
        "create_invite_event", title="Birthday dinner",
        start="2026-12-10T19:00:00+00:00", end="2026-12-10T22:00:00+00:00",
        location="Joe's Diner", city="London",
        description="Bring cake", max_attendees=10,
    )

    assert created["title"] == "Birthday dinner"
    assert created["status"] == "draft"
    assert created["is_published"] is False
    assert created["place"]["title"] == "Joe's Diner"
    sent = invites.created[0]
    assert sent["time"].start == START
    assert sent["time"].end == END
    assert sent["notes"] == "Bring cake"
    assert sent["max_attendees"] == 10


async def test_create_event_rejects_end_before_start(call, invites):
    with pytest.raises(ToolCallError, match="earlier than start"):
        await call("create_invite_event", title="Nope",
                   start="2026-12-10T19:00:00+00:00",
                   end="2026-12-10T18:00:00+00:00")


async def test_publish_event(call, invites):
    invites.add(make_event(title="Draft", record_change_tag="tag-1"))

    published = await call("publish_invite_event", event_id="EVT-1")

    assert published["is_published"] is True
    assert published["status"] == "published"


async def test_cancel_event(call, invites):
    invites.add(make_event(title="Party", is_published=True))

    cancelled = await call("cancel_invite_event", event_id="EVT-1")

    assert cancelled["is_cancelled"] is True
    assert cancelled["status"] == "cancelled"


async def test_cancel_unknown_event(call, invites):
    with pytest.raises(ToolCallError, match="get_invite_events"):
        await call("cancel_invite_event", event_id="EVT-nope")


# --- create_invite_link ---------------------------------------------------------

async def test_create_invite_link(call, invites):
    invites.add(make_event(is_published=True))

    invitation = await call("create_invite_link", event_id="EVT-1",
                            guest_name="Sam", emails=["sam@example.com"])

    assert invitation["url"] == "https://www.icloud.com/invites/ONE-TIME-GUID"
    assert invitation["name"] == "Sam"
    assert invitation["emails"] == ["sam@example.com"]


async def test_create_invite_link_needs_a_contact(call, invites):
    invites.add(make_event(is_published=True))

    with pytest.raises(ToolCallError, match="email address or phone number"):
        await call("create_invite_link", event_id="EVT-1")


async def test_create_invite_link_only_on_hosted_events(call, invites):
    invites.add(make_event(scope=EventScope.SHARED, is_published=True))

    with pytest.raises(ToolCallError, match="Apple Invites error"):
        await call("create_invite_link", event_id="EVT-1",
                   emails=["sam@example.com"])


# --- error mapping --------------------------------------------------------------

async def test_rate_limit_error_is_actionable(call, invites, monkeypatch):
    def rate_limited():
        raise InvitesRateLimited("too many", retry_after=30)
    monkeypatch.setattr(invites, "events", rate_limited)

    with pytest.raises(ToolCallError, match="rate limiting.*30 seconds"):
        await call("get_invite_events")
