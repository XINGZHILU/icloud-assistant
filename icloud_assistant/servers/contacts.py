"""The icloud-contacts server."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-contacts", "iCloud Contacts")

from icloud_assistant.contacts import tools  # noqa: E402

tools.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
