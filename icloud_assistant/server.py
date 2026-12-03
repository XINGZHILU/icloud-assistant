"""Entry point: loads every feature's tools and serves them over stdio."""
from icloud_assistant.app import mcp

# Each feature module registers its tools on `mcp` when imported.
# To add a feature, create a subpackage with a tools.py and import it here.
import icloud_assistant.calendar.tools  # noqa: E402,F401
import icloud_assistant.reminders.tools  # noqa: E402,F401
import icloud_assistant.notes.tools  # noqa: E402,F401
import icloud_assistant.contacts.tools


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
