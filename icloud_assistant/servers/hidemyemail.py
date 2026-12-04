"""The icloud-hidemyemail server."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-hidemyemail", "Hide My Email")

from icloud_assistant.hidemyemail import tools  # noqa: E402

tools.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
