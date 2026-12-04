"""The icloud-drive server."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-drive", "iCloud Drive")

from icloud_assistant.drive import tools  # noqa: E402

tools.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
