"""Hide My Email tools: the user's iCloud email aliases, through pyicloud."""
from collections.abc import Callable
from typing import Annotated, Any, TypedDict, TypeVar

from pydantic import Field
from pyicloud.exceptions import PyiCloudException

from icloud_assistant.app import ToolError
from icloud_assistant.icloud import login


class AliasDict(TypedDict):
    """One Hide My Email alias, as the tools return it."""

    id: str | None
    address: str | None
    label: str | None
    note: str | None
    active: bool | None
    forward_to: str | None


class GeneratedAliasDict(TypedDict):
    """A freshly generated Hide My Email address, not yet on the account."""

    address: str


AliasId = Annotated[str, Field(
    description=(
        "ID of the alias, exactly as it appears in the 'id' field of "
        "list_email_aliases or in the result of reserve_email_alias. "
        "This is Apple's anonymousId, not the email address itself."
    ),
)]


def _to_alias_dict(alias: dict[str, Any]) -> AliasDict:
    is_active = alias.get("isActive")
    return {
        "id": alias.get("anonymousId"),
        "address": alias.get("hme"),
        "label": alias.get("label"),
        "note": alias.get("note"),
        "active": None if is_active is None else bool(is_active),
        "forward_to": alias.get("forwardToEmail"),
    }


T = TypeVar("T")


def _service(call: Callable[[Any], T]) -> T:
    """Run one Hide My Email service call, mapping pyicloud errors to ToolError."""
    try:
        return call(login().hidemyemail)
    except PyiCloudException as error:
        raise ToolError(f"iCloud's Hide My Email service failed: {error}")


def generate_email_alias() -> GeneratedAliasDict:
    """Generate a new iCloud Hide My Email address.

    Returns a candidate address such as 'word-word42@privaterelay.appleid.com'.
    Nothing is saved on the user's account yet: the address is only kept if
    reserve_email_alias is called next with it, so call this again for a
    different candidate. Use this when the user wants a fresh alias to give
    out for a sign-up, shop or newsletter.
    """
    address = _service(lambda svc: svc.generate())
    if not address:
        raise ToolError("iCloud did not return a new address. Try again.")
    return {"address": address}


def reserve_email_alias(
    address: Annotated[str, Field(
        description=(
            "The address to keep, exactly as generate_email_alias returned it "
            "in the 'address' field."
        ),
    )],
    label: Annotated[str, Field(
        description=(
            "A short label reminding the user where the alias is used, such as "
            "'Netflix' or 'Acme newsletter'. Apple shows it next to the address."
        ),
    )],
    note: Annotated[str | None, Field(
        description="An optional longer note for the alias. Pass null for Apple's default.",
    )] = None,
) -> AliasDict:
    """Keep a generated Hide My Email address as a new alias on the user's account.

    This is the second step after generate_email_alias: pass the candidate
    'address' it returned, with a label (and optional note) so the user can
    later tell their aliases apart. This writes to the user's real iCloud
    account, so confirm the label with them first. Returns the new alias's
    details, including its 'id' for update_email_alias.
    """
    result = _service(
        lambda svc: svc.reserve(address, label, "Generated" if note is None else note)
    )
    return _to_alias_dict(result)


def update_email_alias(
    anonymous_id: AliasId,
    label: Annotated[str | None, Field(
        description="New label. Pass null to leave it unchanged.",
    )] = None,
    note: Annotated[str | None, Field(
        description=(
            "New note. Pass an empty string to clear it, null to leave it unchanged."
        ),
    )] = None,
    active: Annotated[bool | None, Field(
        description=(
            "False deactivates the alias: mail sent to it stops forwarding to the "
            "user's inbox, but it stays on the account and can be turned back on "
            "later. True reactivates a deactivated alias. Pass null to leave it "
            "unchanged."
        ),
    )] = None,
) -> AliasDict:
    """Change the label, note or active state of an existing Hide My Email alias.

    Get the alias's id from list_email_aliases, or reuse the id
    reserve_email_alias returned, then pass only the fields to change: every
    parameter left null keeps its current value. Several fields can change in
    one call. This writes to the user's real iCloud account, so confirm the
    changes with them first. Deactivation is reversible; there is deliberately
    no tool to delete an alias, as deleting is permanent — the user must do
    that themselves in iCloud settings. Returns the alias's updated details.
    Fails if no alias has that id.
    """
    if label is None and note is None and active is None:
        raise ToolError("Nothing to change: pass a new label, note or active.")

    if label is not None or note is not None:
        if label is None:
            # Apple's update always sends a label, so fetch the current one to
            # keep it while only the note changes.
            current = _service(lambda svc: svc[anonymous_id])
            if not current:
                raise ToolError(
                    f"Alias '{anonymous_id}' not found. Call list_email_aliases for alias IDs."
                )
            label = current.get("label")
            if not label:
                raise ToolError(
                    f"Could not read the current label of alias '{anonymous_id}'. "
                    "Pass label explicitly to update this alias."
                )
        _service(lambda svc: svc.update_metadata(anonymous_id, label, note))

    if active is False:
        _service(lambda svc: svc.deactivate(anonymous_id))
    elif active is True:
        _service(lambda svc: svc.reactivate(anonymous_id))

    updated = _service(lambda svc: svc[anonymous_id])
    if not updated:
        raise ToolError(
            f"Alias '{anonymous_id}' not found. Call list_email_aliases for alias IDs."
        )
    return _to_alias_dict(updated)


def list_email_aliases() -> list[AliasDict]:
    """List the user's existing Hide My Email aliases.

    Returns each alias's id (the anonymous_id other tools take), its address,
    label and note, whether mail sent to it is currently forwarded (active)
    and which of the user's addresses it forwards to. An empty list means the
    user has no aliases yet: create one with generate_email_alias followed by
    reserve_email_alias.
    """
    return [_to_alias_dict(alias) for alias in _service(lambda svc: list(svc))]


TOOLS = (generate_email_alias, reserve_email_alias, update_email_alias, list_email_aliases,)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
