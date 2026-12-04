"""Entry point: loads every feature's tools on one server and serves them over stdio."""
from icloud_assistant.app import create_server

mcp = create_server("icloud-assistant", "iCloud Assistant")

# Each feature module registers its tools on `mcp` through its register() call.
from icloud_assistant.account import tools as account  # noqa: E402
from icloud_assistant.calendar import tools as calendar  # noqa: E402
from icloud_assistant.contacts import tools as contacts  # noqa: E402
from icloud_assistant.devices import tools as devices  # noqa: E402
from icloud_assistant.drive import tools as drive  # noqa: E402
from icloud_assistant.hidemyemail import tools as hidemyemail  # noqa: E402
from icloud_assistant.invites import tools as invites  # noqa: E402
from icloud_assistant.mail import tools as mail  # noqa: E402
from icloud_assistant.notes import tools as notes  # noqa: E402
from icloud_assistant.photos import tools as photos  # noqa: E402
from icloud_assistant.reminders import tools as reminders  # noqa: E402

for module in (
        calendar, reminders, mail, invites, contacts,
        notes, drive, photos,
        account, hidemyemail, devices,
):
    module.register(mcp)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
