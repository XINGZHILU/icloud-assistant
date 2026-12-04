"""The icloud-devices server."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-devices", "Find My Devices")

from icloud_assistant.devices import tools  # noqa: E402

tools.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
