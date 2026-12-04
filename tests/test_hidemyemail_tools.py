"""Hide My Email tools, called through MCP against a fake iCloud."""
from types import SimpleNamespace

import pytest
from pyicloud.exceptions import PyiCloudAPIResponseException

import icloud_assistant.hidemyemail.tools as hidemyemail_tools
from conftest import ToolCallError

pytestmark = pytest.mark.anyio


class FakeHideMyEmailService:
    """An in-memory stand-in for pyicloud's HideMyEmailService (raw dict API)."""

    def __init__(self):
        self.aliases: dict[str, dict] = {}
        self.generated: list[str] = []

    def add(self, hme=None, label="Alias", note="", is_active=True, anonymous_id=None):
        """Store a raw alias dict, as Apple's list/get endpoints return it."""
        anonymous_id = anonymous_id or f"anon-{len(self.aliases) + 1}"
        alias = {
            "anonymousId": anonymous_id,
            "hme": hme or f"{anonymous_id}@privaterelay.appleid.com",
            "label": label,
            "note": note,
            "isActive": is_active,
            "forwardToEmail": "me@icloud.com",
        }
        self.aliases[anonymous_id] = alias
        return dict(alias)

    def generate(self):
        address = f"relay{len(self.generated) + 1}@privaterelay.appleid.com"
        self.generated.append(address)
        return address

    def reserve(self, email, label, note="Generated"):
        return self.add(hme=email, label=label, note=note)

    def __iter__(self):
        return iter(list(self.aliases.values()))

    def __getitem__(self, anonymous_id):
        # The real get endpoint returns response["result"], which is {} for an
        # unknown id.
        return dict(self.aliases.get(anonymous_id, {}))

    def update_metadata(self, anonymous_id, label, note=None):
        if anonymous_id not in self.aliases:
            raise PyiCloudAPIResponseException(f"unknown alias {anonymous_id}")
        alias = self.aliases[anonymous_id]
        alias["label"] = label
        if note is not None:
            alias["note"] = note
        return dict(alias)

    def deactivate(self, anonymous_id):
        if anonymous_id not in self.aliases:
            raise PyiCloudAPIResponseException(f"unknown alias {anonymous_id}")
        self.aliases[anonymous_id]["isActive"] = False
        return {"anonymousId": anonymous_id}

    def reactivate(self, anonymous_id):
        if anonymous_id not in self.aliases:
            raise PyiCloudAPIResponseException(f"unknown alias {anonymous_id}")
        self.aliases[anonymous_id]["isActive"] = True
        return {"anonymousId": anonymous_id}


@pytest.fixture
def hidemyemail(monkeypatch) -> FakeHideMyEmailService:
    """Fake Hide My Email service, wired in wherever the tools call login()."""
    fake = FakeHideMyEmailService()
    api = SimpleNamespace(hidemyemail=fake)
    monkeypatch.setattr(hidemyemail_tools, "login", lambda: api)
    return fake


# --- generate_email_alias / reserve_email_alias --------------------------------

async def test_generate_returns_a_candidate_nothing_is_kept(call, hidemyemail):
    result = await call("generate_email_alias")

    assert result["address"].endswith("@privaterelay.appleid.com")
    assert hidemyemail.aliases == {}  # only reserve_email_alias saves it


async def test_generate_empty_answer_is_an_error(call, hidemyemail, monkeypatch):
    monkeypatch.setattr(hidemyemail, "generate", lambda: None)

    with pytest.raises(ToolCallError, match="did not return"):
        await call("generate_email_alias")


async def test_reserve_keeps_the_generated_address_with_its_label(call, hidemyemail):
    address = (await call("generate_email_alias"))["address"]

    alias = await call("reserve_email_alias", address=address, label="Netflix")

    assert alias["address"] == address
    assert (alias["label"], alias["note"], alias["active"]) == ("Netflix", "Generated", True)
    assert alias["id"]
    assert hidemyemail.aliases[alias["id"]]["hme"] == address


async def test_reserve_stores_an_explicit_note(call, hidemyemail):
    address = (await call("generate_email_alias"))["address"]

    alias = await call("reserve_email_alias", address=address, label="Shop", note="For receipts")

    assert hidemyemail.aliases[alias["id"]]["note"] == "For receipts"


# --- list_email_aliases ---------------------------------------------------------

async def test_list_returns_each_alias_with_its_id(call, hidemyemail):
    hidemyemail.add(hme="one@privaterelay.appleid.com", label="One")
    hidemyemail.add(hme="two@privaterelay.appleid.com", label="Two", is_active=False)

    aliases = await call("list_email_aliases")

    assert [(a["address"], a["label"], a["active"]) for a in aliases] == [
        ("one@privaterelay.appleid.com", "One", True),
        ("two@privaterelay.appleid.com", "Two", False),
    ]
    assert all(a["id"] and a["forward_to"] == "me@icloud.com" for a in aliases)


async def test_list_empty_when_the_user_has_no_aliases(call, hidemyemail):
    assert await call("list_email_aliases") == []


# --- update_email_alias ----------------------------------------------------------

async def test_update_label_and_note(call, hidemyemail):
    alias = hidemyemail.add(label="Old", note="old note")

    updated = await call(
        "update_email_alias", anonymous_id=alias["anonymousId"], label="New", note="new note")

    assert (updated["label"], updated["note"]) == ("New", "new note")
    stored = hidemyemail.aliases[alias["anonymousId"]]
    assert (stored["label"], stored["note"]) == ("New", "new note")


async def test_update_note_only_keeps_the_current_label(call, hidemyemail):
    alias = hidemyemail.add(label="Keep me")

    updated = await call("update_email_alias", anonymous_id=alias["anonymousId"], note="n")

    assert (updated["label"], updated["note"]) == ("Keep me", "n")


async def test_deactivate_stops_forwarding_and_reactivate_turns_it_back_on(call, hidemyemail):
    alias = hidemyemail.add(is_active=True)

    off = await call("update_email_alias", anonymous_id=alias["anonymousId"], active=False)

    assert off["active"] is False
    assert hidemyemail.aliases[alias["anonymousId"]]["isActive"] is False

    on = await call("update_email_alias", anonymous_id=alias["anonymousId"], active=True)

    assert on["active"] is True
    assert hidemyemail.aliases[alias["anonymousId"]]["isActive"] is True


async def test_update_with_nothing_to_change(call, hidemyemail):
    with pytest.raises(ToolCallError, match="Nothing to change"):
        await call("update_email_alias", anonymous_id="anon-1")


async def test_update_unknown_alias_points_to_list_email_aliases(call, hidemyemail):
    # A note-only update fetches the alias first and finds nothing.
    with pytest.raises(ToolCallError, match="list_email_aliases"):
        await call("update_email_alias", anonymous_id="anon-nope", note="x")

    # A deactivate on an unknown id fails in the service and comes back mapped.
    with pytest.raises(ToolCallError, match="Hide My Email service failed"):
        await call("update_email_alias", anonymous_id="anon-nope", active=False)


async def test_api_errors_come_back_as_tool_errors(call, hidemyemail, monkeypatch):
    def explode():
        raise PyiCloudAPIResponseException("boom")

    monkeypatch.setattr(hidemyemail, "generate", explode)

    with pytest.raises(ToolCallError, match="Hide My Email service failed"):
        await call("generate_email_alias")


async def test_there_is_no_delete_tool(call, hidemyemail):
    # Deleting an alias is permanent, so it is deliberately not offered.
    with pytest.raises(ToolCallError):
        await call("delete_email_alias", anonymous_id="anon-1")
