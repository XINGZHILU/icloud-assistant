"""Sign in to iCloud for the Reminders tools, through pyicloud.

The MCP server talks to its host over stdin/stdout, so it can never ask for a 2FA
code. Sign in once from a terminal instead; pyicloud then keeps a trusted session
that the server reuses until Apple asks for 2FA again (roughly every two months):

    python -m personal_assistant.apple_reminder.client

Run it from the plugin folder, as the same user the agent host runs as.
"""
import getpass
import sys
from functools import cache
from pathlib import Path

import keyring
from keyring.errors import KeyringError
from pyicloud import PyiCloudService
from pyicloud.exceptions import (
    PyiCloudAcceptTermsException,
    PyiCloudAPIResponseException,
    PyiCloudFailedLoginException,
)

from personal_assistant.app import ToolError
from personal_assistant.config import require

# pyicloud's default is the temp folder, which Windows cleanup can empty, forcing a
# new 2FA sign-in. Keep the session in the home folder instead.
SESSION_DIR = Path.home() / ".pyicloud"
KEYRING_SERVICE = "pyicloud://icloud-password"  # the entry pyicloud itself reads
SIGN_IN_COMMAND = (
    "`personal-assistant-signin` (or `python -m "
    "personal_assistant.apple_reminder.client` from the plugin folder)"
)


def stored_password(apple_id: str) -> str | None:
    """ICLOUD_PASSWORD from the credentials files, else the one sign-in saved in the
    OS keychain (Windows Credential Manager, macOS Keychain)."""
    try:
        return require("ICLOUD_PASSWORD")
    except ToolError:
        pass
    try:
        return keyring.get_password(KEYRING_SERVICE, apple_id)
    except KeyringError:
        return None


def connect(apple_id: str, password: str) -> PyiCloudService:
    return PyiCloudService(apple_id, password, cookie_directory=str(SESSION_DIR))


@cache
def login() -> PyiCloudService:
    """The signed-in iCloud session for the tools. Never prompts: when Apple needs
    the user, it fails with a message the agent can pass on."""
    apple_id = require("ICLOUD_USER")
    password = stored_password(apple_id)
    if not password:
        raise ToolError(
            f"No iCloud password is saved. Ask the user to run `{SIGN_IN_COMMAND}` "
            "in a terminal on this computer, then try again."
        )
    try:
        api = connect(apple_id, password)
    except PyiCloudAcceptTermsException:
        raise ToolError(
            "Apple wants the user to accept new iCloud terms. Ask them to sign in at "
            "icloud.com once, then try again."
        )
    except PyiCloudFailedLoginException as error:
        raise ToolError(
            f"Apple rejected the iCloud sign-in ({error}). Ask the user to run "
            f"`{SIGN_IN_COMMAND}` in a terminal on this computer."
        )
    except PyiCloudAPIResponseException as error:
        raise ToolError(f"Could not reach iCloud: {error}")

    if api.requires_2fa or api.requires_2sa:
        raise ToolError(
            "iCloud needs a new two-factor code. Ask the user to run "
            f"`{SIGN_IN_COMMAND}` in a terminal on this computer, then try again."
        )
    return api


def sign_in() -> None:
    """Interactive sign-in: password and 2FA code, then save a trusted session."""
    apple_id = require("ICLOUD_USER")
    password = stored_password(apple_id)

    api = None
    while api is None:
        retry = password is not None  # a saved password may be out of date: ask once
        password = password or getpass.getpass(f"Apple ID password for {apple_id}: ")
        try:
            api = connect(apple_id, password)
        except PyiCloudAcceptTermsException:
            sys.exit("Sign in at icloud.com once to accept Apple's new terms, then run this again.")
        except PyiCloudFailedLoginException as error:
            if not retry:
                sys.exit(f"Apple rejected the sign-in: {error}")
            print(f"Apple rejected the saved password ({error}). If ICLOUD_PASSWORD is set "
                  "in a credentials file, update it there too.")
            password = None

    if api.requires_2sa and not api.requires_2fa:
        sys.exit("This Apple ID uses the old two-step verification, which is not supported.")
    if api.requires_2fa:
        code = input("Enter the 2FA code shown on your Apple device: ").strip()
        if not api.validate_2fa_code(code):
            sys.exit("That code was not accepted. Run this again to get a new one.")
    if not api.is_trusted_session:
        api.trust_session()

    try:
        if keyring.get_password(KEYRING_SERVICE, apple_id) != password:
            keyring.set_password(KEYRING_SERVICE, apple_id, password)
        saved = "Password saved in the system keychain."
    except KeyringError:
        saved = "No system keychain found: set ICLOUD_PASSWORD in the credentials file."

    lists = [lst.title for lst in api.reminders.lists() if not lst.deleted and not lst.is_group]
    print(f"Signed in. Session saved in {SESSION_DIR}. {saved}")
    print(f"Reminder lists: {', '.join(lists) or '(none)'}")


def main() -> None:
    try:
        sign_in()
    except ToolError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
