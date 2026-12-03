from functools import cache

import caldav
from caldav.collection import Principal

from personal_assistant.config import require


@cache
def get_principal() -> Principal:
    """Connect to iCloud on first use, so other features still start without calendar credentials."""
    client = caldav.DAVClient(
        url="https://caldav.icloud.com",
        username=require("ICLOUD_USER"),          # your Apple ID email
        password=require("ICLOUD_APP_PASSWORD"),  # the app-specific password
    )
    return client.principal()
