"""The icloud-calendar server."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-calendar", "iCloud Calendar")

from icloud_assistant.calendar import tools  # noqa: E402

tools.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
