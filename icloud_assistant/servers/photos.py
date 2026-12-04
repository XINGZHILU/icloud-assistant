"""The icloud-photos server."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-photos", "iCloud Photos")

from icloud_assistant.photos import tools  # noqa: E402

tools.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
