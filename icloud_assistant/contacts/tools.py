"""iCloud Contacts tools: the user's contacts and their own 'me' card, through pyicloud."""
from typing import Annotated, Any, TypedDict

from pydantic import Field

from icloud_assistant.icloud import login


class ContactDict(TypedDict):
    id: str | None
    first_name: str | None
    last_name: str | None
    company_name: str | None
    is_company: bool | None
    phones: list[str]
    emails: list[str]


def _to_contact_dict(contact: dict[str, Any]) -> ContactDict:
    return {
        "id": contact.get("contactId"),
        "first_name": contact.get("firstName"),
        "last_name": contact.get("lastName"),
        "company_name": contact.get("companyName"),
        "is_company": contact.get("isCompany"),
        "phones": [p["field"] for p in contact.get("phones", [])],
        "emails": [e["field"] for e in contact.get("emailAddresses", [])],
    }


def _matches(contact: ContactDict, query: str) -> bool:
    text = " ".join(
        part for part in (
            contact["first_name"], contact["last_name"], contact["company_name"],
            *contact["phones"], *contact["emails"],
        ) if part
    )
    return query.lower() in text.lower()


def get_contacts(
        query: Annotated[str | None, Field(
            description=(
                "Text to search for in names, companies, phone numbers and email "
                "addresses, case-insensitive. Pass null to return every contact."
            ),
        )] = None,
) -> list[ContactDict]:
    """List or search the user's iCloud contacts.

    Returns each contact's id, first_name, last_name, company_name, is_company,
    phones and emails. Fields a contact doesn't have come back null or empty;
    company contacts often have no first or last name — look in company_name.
    Without a query every contact is returned, which can be a long list, so
    prefer a query. Contacts can't be created, changed or deleted here.
    """
    contacts = login().contacts.all
    if contacts is None:
        return []
    result = [_to_contact_dict(contact) for contact in contacts]
    if query:
        result = [contact for contact in result if _matches(contact, query)]
    return result


def get_personal_info() -> ContactDict:
    """Read the user's own iCloud 'me' contact card.

    Returns the same fields as get_contacts: id, name, company, phone numbers
    and email addresses.
    """
    # pyicloud's contacts.me omits the locale/order params that the mecard
    # endpoint requires, so call it directly instead.
    svc = login().contacts
    params = dict(svc.params)
    params.update({"locale": "en_US", "order": "last,first"})
    data = svc.session.get(
        f"{svc.service_root}/co/mecard", params=params
    ).json()
    return _to_contact_dict(data["contacts"][0])


if __name__ == "__main__":
    print(get_personal_info())


TOOLS = (get_contacts, get_personal_info,)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
