"""Apple Mail tools: the user's iCloud mail folders, messages and drafts, through pyicloud."""
import mimetypes
from email.utils import parseaddr
from itertools import islice
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field
from pyicloud.exceptions import PyiCloudException
from pyicloud.services.mail import MailDraft, MailFolder, MailMessage, MailService
from pyicloud.services.mail.exceptions import (
    MailError,
    MailWriteRejected,
    MailWriteUncertain,
)

from icloud_assistant.icloud import login
from icloud_assistant.mail.mail import (
    INBOX_FOLDER_NAME,
    TRASH_FOLDER_NAME,
    MailDraftDict,
    MailFolderDict,
    MailMessageDetailDict,
    MailMessageDict,
    body_text_and_html,
    detail_to_dict,
    draft_to_dict,
    folder_to_dict,
    message_to_dict,
)

FolderId = Annotated[str, Field(
    description=(
        "ID of one of the user's mail folders, exactly as it appears in the 'id' "
        "field of get_mail_folders. This is not the folder's display name."
    ),
)]
OptionalFolderId = Annotated[str | None, Field(
    description=(
        "Folder ID from get_mail_folders to look in. Pass null to search every "
        "folder until the message is found (slower, but works when the folder "
        "is unknown)."
    ),
)]
MessageId = Annotated[str, Field(
    description=(
        "ID of the message, as returned in the 'id' field by get_mail_messages, "
        "read_mail_message, or a draft's 'draft_id'. Message IDs are only unique "
        "inside their folder."
    ),
)]
DraftId = Annotated[str, Field(
    description=(
        "The 'draft_id' returned by create_mail_draft or edit_mail_draft. Only "
        "drafts created or edited through these tools in this session can be "
        "edited, sent or discarded; drafts made in other mail apps cannot."
    ),
)]
Limit = Annotated[int, Field(
    ge=1, le=1000,
    description="Maximum number of messages to return, newest first.",
)]
SearchField = Literal["all", "subject", "from", "to", "cc", "body"]

# Flag state can't be read off a message's opaque flags integer; the only
# reliable signal is the server-side unread/flagged message filter. Scans are
# capped so listing a mailbox never turns into a full enumeration.
_FLAG_SCAN_LIMIT = 2000

# MailDraft handles (recipients, sender, threading, attachment references) can't
# be rebuilt from a message ID, so live drafts are kept here between calls.
_DRAFT_HANDLES: dict[str, MailDraft] = {}


def _mail() -> MailService:
    return login().mail


def _run(fn):
    """Translate pyicloud Mail failures into agent-facing ToolErrors."""
    try:
        return fn()
    except MailWriteUncertain as error:
        raise ToolError(
            "iCloud Mail could not confirm the change; it may already have been "
            "applied. Check the current mail state (for example with "
            f"get_mail_messages or get_mail_folders) before retrying. Detail: {error}"
        )
    except MailWriteRejected as error:
        raise ToolError(f"iCloud Mail rejected the change: {error}")
    except MailError as error:
        raise ToolError(f"iCloud Mail error: {error}")
    except PyiCloudException as error:
        raise ToolError(f"Could not reach iCloud Mail: {error}")
    except ValueError as error:
        raise ToolError(str(error))
    except OSError as error:
        raise ToolError(f"Could not reach iCloud Mail: {error}")


def _folders(mail: MailService) -> list[MailFolder]:
    return _run(mail.folders)


def _folder_or_fail(mail: MailService, folder_id: str) -> MailFolder:
    for folder in _folders(mail):
        if folder.id == folder_id:
            return folder
    raise ToolError(
        f"Mail folder '{folder_id}' not found. Call get_mail_folders for the folder IDs."
    )


def _named_folder(mail: MailService, name: str) -> MailFolder:
    for folder in _folders(mail):
        if folder.name == name:
            return folder
    raise ToolError(
        f"No '{name}' mail folder found. Call get_mail_folders to see the user's folders."
    )


def _find_message(mail: MailService, message_id: str, folder_id: str | None) -> MailMessage:
    folders = [_folder_or_fail(mail, folder_id)] if folder_id else _folders(mail)
    for folder in folders:
        if folder.uid_validity is None or folder.uid_validity < 1:
            continue  # the service requires a positive UID validity for lookups
        message = _run(lambda: mail.message(folder, message_id))
        if message is not None:
            return message
    where = f" in folder '{folder_id}'" if folder_id else ""
    raise ToolError(
        f"Message '{message_id}' not found{where}. Call get_mail_messages for message IDs."
    )


def _filtered_messages(
        mail: MailService, folder: MailFolder, filter_by: str, limit: int
) -> tuple[list[MailMessage], bool]:
    """(messages, complete): the filtered scan capped at limit messages."""
    messages = list(islice(
        mail.iter_filtered_messages(folder, filter_by=filter_by, page_size=min(limit, 200)),
        limit + 1,
    ))
    complete = len(messages) <= limit
    return messages[:limit], complete


def _filtered_ids(mail: MailService, folder: MailFolder, filter_by: str) -> tuple[set, bool]:
    messages, complete = _filtered_messages(mail, folder, filter_by, _FLAG_SCAN_LIMIT)
    return {m.id for m in messages}, complete


class _Flags:
    """Lazily fetch the folder's unread/flagged message ID sets for annotation."""

    def __init__(self, mail: MailService, folder: MailFolder) -> None:
        self._mail = mail
        self._folder = folder
        self._unread: tuple[set, bool] | None = None
        self._flagged: tuple[set, bool] | None = None

    def read(self, message: MailMessage) -> bool | None:
        if self._unread is None:
            self._unread = _filtered_ids(self._mail, self._folder, "unread")
        ids, complete = self._unread
        if message.id in ids:
            return False
        return True if complete else None

    def flagged(self, message: MailMessage) -> bool | None:
        if self._flagged is None:
            self._flagged = _filtered_ids(self._mail, self._folder, "flagged")
        ids, complete = self._flagged
        if message.id in ids:
            return True
        return False if complete else None


def _summary(
        message: MailMessage,
        flags: _Flags,
        preview: str | None = None,
        known_read: bool | None = None,
        known_flagged: bool | None = None,
) -> MailMessageDict:
    return message_to_dict(
        message,
        read=flags.read(message) if known_read is None else known_read,
        flagged=flags.flagged(message) if known_flagged is None else known_flagged,
        preview=preview,
    )


def _upload_attachments(mail: MailService, paths: list[str] | None):
    uploaded = []
    for raw in paths or []:
        path = Path(raw).expanduser()
        if not path.is_file():
            raise ToolError(f"Attachment file '{raw}' does not exist or is not a file.")
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        uploaded.append(_run(
            lambda p=path, ct=content_type: mail.upload_draft_attachment(
                p.read_bytes(), filename=p.name, content_type=ct
            )
        ))
    return tuple(uploaded)


def _sender(mail: MailService, sender: str | None) -> str:
    if sender:
        return sender
    senders = _run(mail.senders)
    if not senders:
        raise ToolError(
            "No enabled iCloud sender address found; set one up in Mail settings first."
        )
    return senders[0].address


def _draft_or_fail(mail: MailService, draft_id: str) -> MailDraft:
    draft = _DRAFT_HANDLES.get(draft_id)
    if draft is None:
        raise ToolError(
            f"Draft '{draft_id}' is not known in this session. Drafts must be created "
            "with create_mail_draft (or edited with edit_mail_draft) before they can "
            "be sent or discarded; drafts made in other mail apps can't be sent "
            "through these tools."
        )
    return draft


def _remember(draft: MailDraft) -> MailDraftDict:
    _DRAFT_HANDLES[draft.message.id] = draft
    return draft_to_dict(draft)


def _draft_bodies(mail: MailService, draft: MailDraft) -> tuple[str, str]:
    """The draft's current (text, html) bodies, so edits can preserve them."""
    try:
        body = _run(lambda: mail.body(draft.message))
    except ToolError:
        raise ToolError(
            "The draft's current body could not be read, so unchanged fields can't "
            "be preserved. Pass 'body' explicitly to replace it."
        )
    text, html = body_text_and_html(draft.message, body)
    return text or "", html or ""


class MailUpdateDict(TypedDict):
    id: str
    changed: bool
    moved_to: str | None
    deleted: bool
    error: str | None


class DownloadDict(TypedDict):
    path: str
    filename: str
    content_type: str
    bytes_written: int


def get_mail_folders() -> list[MailFolderDict]:
    """List the user's iCloud Mail folders.

    Returns each folder's id (what the other mail tools take as folder_id),
    name, role inferred from Apple's server names ('inbox', 'trash', 'drafts',
    'sent', 'junk', 'archive', or null for custom folders), message_count when
    the server reports it, and is_drafts marking the folder drafts belong to.
    Call this first whenever you don't already have a folder's id.
    """
    mail = _mail()
    try:
        drafts_id = _run(mail.draft_folder).id
    except ToolError:
        drafts_id = None
    return [folder_to_dict(folder, drafts_id) for folder in _folders(mail)]


def get_mail_messages(
        folder_id: Annotated[str | None, Field(
            description=(
                "Folder ID from get_mail_folders to list. Pass null for the Inbox."
            ),
        )] = None,
        query: Annotated[str | None, Field(
            description=(
                "Text to search for in the folder, matched against the fields "
                "named by search_field. Pass null for a plain newest-first listing."
            ),
        )] = None,
        search_field: Annotated[SearchField, Field(
            description=(
                "Which part of messages 'query' matches: 'all' (subject, to, from, "
                "cc and body), or just 'subject', 'from', 'to', 'cc' or 'body'."
            ),
        )] = "all",
        sender: Annotated[str | None, Field(
            description=(
                "Only return messages whose sender contains this text "
                "(case-insensitive). Applied to the returned page."
            ),
        )] = None,
        unread_only: Annotated[bool, Field(
            description="True to return only unread messages in the folder.",
        )] = False,
        flagged_only: Annotated[bool, Field(
            description="True to return only flagged messages in the folder.",
        )] = False,
        limit: Limit = 50,
) -> list[MailMessageDict]:
    """List, search or filter messages in one iCloud Mail folder.

    Returns message summaries: id, uid, folder, thread_id, subject, sender, to,
    cc, date (ISO 8601), size, has_attachments, read, flagged and preview (a
    snippet the server supplies for search hits, else null). A null read or
    flagged means the state couldn't be determined within the scan budget.
    Combine query with sender/unread_only/flagged_only to narrow results. Pass
    a message's 'id' (with 'folder_id' if known) to read_mail_message. Search
    results expand each matching thread, so a single hit can return several
    messages.
    """
    mail = _mail()
    folder = (
        _folder_or_fail(mail, folder_id)
        if folder_id
        else _named_folder(mail, INBOX_FOLDER_NAME)
    )

    known_read = False if unread_only else None
    known_flagged = True if flagged_only else None
    previews: dict[str, str | None] = {}

    if query and query.strip():
        page = _run(lambda: mail.search(folder, query, field=search_field, limit=limit))
        messages: list[MailMessage] = []
        seen: set[str] = set()
        for hit in page.results:
            previews[hit.id] = hit.preview
            thread = _run(lambda h=hit: mail.thread_messages(folder, h.id, limit=limit))
            for message in thread.messages:
                if message.id not in seen:
                    seen.add(message.id)
                    messages.append(message)
        messages.sort(key=lambda m: m.internal_date or 0, reverse=True)
        messages = messages[:limit]
    elif unread_only and flagged_only:
        unread, _ = _filtered_messages(mail, folder, "unread", _FLAG_SCAN_LIMIT)
        flagged_ids, _ = _filtered_ids(mail, folder, "flagged")
        messages = [m for m in unread if m.id in flagged_ids]
        messages.sort(key=lambda m: m.internal_date or 0, reverse=True)
        messages = messages[:limit]
    elif unread_only or flagged_only:
        messages, _ = _filtered_messages(
            mail, folder, "unread" if unread_only else "flagged", limit
        )
    else:
        messages = _run(lambda: mail.messages(folder, limit=limit)).messages

    if sender:
        needle = sender.casefold()
        messages = [m for m in messages if needle in (m.sender or "").casefold()]

    flags = _Flags(mail, folder)
    return [
        _summary(
            message, flags,
            preview=previews.get(message.thread_id),
            known_read=known_read,
            known_flagged=known_flagged,
        )
        for message in messages
    ]


def read_mail_message(
        message_id: MessageId,
        folder_id: OptionalFolderId = None,
        include_thread: Annotated[bool, Field(
            description=(
                "True to also return summaries of the other messages in this "
                "message's thread (the 'thread' field), when it has one."
            ),
        )] = False,
) -> MailMessageDetailDict:
    """Read one iCloud Mail message in full.

    Get the message's id from get_mail_messages (pass folder_id too if known —
    without it every folder is searched). Returns the summary fields plus
    'headers' (the message's raw header block), 'text' and 'html' body parts
    (null when the message has no plain-text/HTML part), 'attachments' — each
    with the 'index' that download_mail_attachment takes — and 'thread', a list
    of message summaries that's only filled when include_thread is true.
    Reading a message does not mark it read.
    """
    mail = _mail()
    message = _find_message(mail, message_id, folder_id)
    flags = _Flags(mail, message.folder)

    preview = None
    if message.preview_id:
        try:
            found = _run(lambda: mail.preview(message))
            preview = None if found is None else found.text
        except ToolError:
            preview = None

    body = None
    if any(not p.is_attachment for p in message.parts):
        try:
            body = _run(lambda: mail.body(message))
        except ToolError:
            body = None

    detail = detail_to_dict(
        message,
        read=flags.read(message),
        flagged=flags.flagged(message),
        preview=preview,
        body=body,
    )
    if include_thread and message.thread_id:
        page = _run(lambda: mail.thread_messages(message.folder, message.thread_id))
        detail["thread"] = [
            _summary(other, flags)
            for other in page.messages
        ]
    return detail


def download_mail_attachment(
        message_id: MessageId,
        part_index: Annotated[int, Field(
            ge=1,
            description=(
                "1-based index of the attachment as shown in read_mail_message's "
                "'attachments' list. Works for ordinary and Mail Drop parts."
            ),
        )],
        path: Annotated[str, Field(
            description=(
                "Local file path to save the attachment to. The file must not "
                "already exist — it is never overwritten."
            ),
        )],
        folder_id: OptionalFolderId = None,
) -> DownloadDict:
    """Save one message attachment to a local file.

    Get the message's id and the attachment's part 'index' from
    read_mail_message's 'attachments' list. Mail Drop items are downloaded
    through their expiring link automatically. Returns the saved path, filename,
    content type and byte count.
    """
    mail = _mail()
    message = _find_message(mail, message_id, folder_id)
    if part_index > len(message.parts):
        raise ToolError(
            f"Message '{message_id}' has only {len(message.parts)} part(s). "
            "Use an 'index' from read_mail_message's attachments list."
        )
    part = message.parts[part_index - 1]
    if not part.is_attachment:
        raise ToolError(
            f"Part {part_index} of message '{message_id}' is not an attachment. "
            "Use an 'index' from read_mail_message's attachments list."
        )
    target = Path(path).expanduser()
    if target.exists():
        raise ToolError(f"'{target}' already exists; choose a different path.")
    if not target.parent.exists():
        target.parent.mkdir(parents=True)

    written = 0

    def _download() -> None:
        nonlocal written
        if part.is_mail_drop or part.id.startswith("cloudpart:"):
            stream = mail.mail_drop_attachment(message, part_index)
        else:
            stream = mail.attachment(message, part.id)
        with stream as chunks, target.open("wb") as out:
            for chunk in chunks:
                out.write(chunk)
                written += len(chunk)

    _run(_download)
    return {
        "path": str(target),
        "filename": part.filename or target.name,
        "content_type": part.content_type,
        "bytes_written": written,
    }


def create_mail_draft(
        to: Annotated[list[str] | None, Field(
            description=(
                "Recipient email addresses. For mode 'reply' a null list replies "
                "to the original sender. An empty recipient list saves a draft "
                "that cannot be sent."
            ),
        )] = None,
        subject: Annotated[str, Field(
            description="Subject line. For replies/forwards the Re:/Fwd: prefix is added automatically.",
        )] = "",
        body: Annotated[str, Field(
            description=(
                "The complete message body as plain text. For replies and forwards "
                "include whatever quoting or forwarded content you want — the "
                "original text is not added automatically."
            ),
        )] = "",
        cc: Annotated[list[str] | None, Field(description="Cc addresses.")] = None,
        bcc: Annotated[list[str] | None, Field(description="Bcc addresses.")] = None,
        mode: Annotated[Literal["new", "reply", "forward"], Field(
            description="'new' for a fresh message; 'reply' or 'forward' need message_id.",
        )] = "new",
        message_id: Annotated[str | None, Field(
            description=(
                "For 'reply' and 'forward': the id of the message being answered "
                "or forwarded, from get_mail_messages or read_mail_message. "
                "Null for 'new'."
            ),
        )] = None,
        folder_id: OptionalFolderId = None,
        sender: Annotated[str | None, Field(
            description=(
                "The iCloud address to send from. Pass null to use the account's "
                "primary address; enabled addresses come from the account's mail "
                "settings."
            ),
        )] = None,
        attachments: Annotated[list[str] | None, Field(
            description=(
                "Local file paths to attach. Each file is uploaded to the draft. "
                "Forwards also keep the original message's attachments."
            ),
        )] = None,
) -> MailDraftDict:
    """Create a mail draft — a new message, reply or forward — without sending it.

    The draft is saved in the user's real iCloud Drafts folder and appears in
    their mail apps, so confirm the details with them first if anything is
    unclear. Nothing is sent: sending always needs a separate send_mail_draft
    call. Returns the new draft's 'draft_id' — keep it for edit_mail_draft,
    send_mail_draft and discard_mail_draft. 'retained_drafts' lists earlier
    versions Apple may keep after forward edits; they are never auto-deleted.
    """
    mail = _mail()
    sender = _sender(mail, sender)
    uploaded = _upload_attachments(mail, attachments)
    recipients = tuple(to or ())

    if mode == "new":
        draft = _run(lambda: mail.create_draft(
            sender=sender,
            subject=subject,
            text=body,
            to=recipients,
            cc=tuple(cc or ()),
            bcc=tuple(bcc or ()),
            attachments=uploaded,
        ))
    else:
        if not message_id:
            raise ToolError(f"message_id is required for a {mode} draft.")
        source = _find_message(mail, message_id, folder_id)
        if mode == "reply":
            if not recipients and source.sender:
                address = parseaddr(source.sender)[1]
                recipients = (address,) if address else ()
            draft = _run(lambda: mail.create_reply_draft(
                source,
                sender=sender,
                to=recipients,
                text=body,
                cc=tuple(cc or ()),
                bcc=tuple(bcc or ()),
                attachments=uploaded,
            ))
        else:
            draft = _run(lambda: mail.create_forward_draft(
                source,
                sender=sender,
                to=recipients,
                text=body,
                cc=tuple(cc or ()),
                bcc=tuple(bcc or ()),
                attachments=uploaded,
            ))
    return _remember(draft)


def edit_mail_draft(
        draft_id: DraftId,
        to: Annotated[list[str] | None, Field(
            description="New recipient list, replacing all To addresses. Pass null to keep them, [] to clear.",
        )] = None,
        subject: Annotated[str | None, Field(
            description="New subject line. Pass null to keep the current one.",
        )] = None,
        body: Annotated[str | None, Field(
            description=(
                "New complete plain-text body. Pass null to keep the current one, "
                "an empty string to clear it."
            ),
        )] = None,
        cc: Annotated[list[str] | None, Field(
            description="New Cc list. Pass null to keep it, [] to clear it.",
        )] = None,
        bcc: Annotated[list[str] | None, Field(
            description="New Bcc list. Pass null to keep it, [] to clear it.",
        )] = None,
        attachments: Annotated[list[str] | None, Field(
            description=(
                "Local file paths to ADD to the draft's attachments. Existing "
                "attachments are kept; they can't be removed individually."
            ),
        )] = None,
) -> MailDraftDict:
    """Change fields of a draft created in this session.

    Pass the draft_id that create_mail_draft (or an earlier edit_mail_draft)
    returned, plus only the fields to change — every parameter left null keeps
    its current value. Editing replaces the draft with a new version, so the
    returned 'draft_id' can differ from the one passed in; always use the newest
    one. This writes to the user's real Drafts folder, so confirm changes with
    them first if anything is unclear. Nothing is sent: sending always needs
    send_mail_draft.
    """
    mail = _mail()
    draft = _draft_or_fail(mail, draft_id)
    text, html = (body, "") if body is not None else _draft_bodies(mail, draft)
    uploaded = draft.attachments + _upload_attachments(mail, attachments)
    saved = _run(lambda: mail.edit_draft(
        draft,
        subject=(draft.message.subject or "") if subject is None else subject,
        text=text,
        html=html,
        to=None if to is None else tuple(to),
        cc=None if cc is None else tuple(cc),
        bcc=None if bcc is None else tuple(bcc),
        attachments=uploaded,
    ))
    _DRAFT_HANDLES.pop(draft_id, None)
    return _remember(saved)


def send_mail_draft(draft_id: DraftId) -> dict:
    """Send a draft created in this session.

    First re-validates the saved draft (recipients, sender, body, attachments);
    if the check fails the error explains why and nothing is sent. On success
    the draft leaves Drafts immediately — there is no undo — so always confirm
    with the user that they want this draft sent before calling. Returns
    'sent': true; delivery to the recipients' servers is Apple's job and is not
    confirmed by this result.
    """
    mail = _mail()
    draft = _draft_or_fail(mail, draft_id)
    try:
        _run(lambda: mail.check_draft(draft))
    except ToolError as error:
        raise ToolError(f"Draft '{draft_id}' isn't sendable: {error}")
    update = _run(lambda: mail.send_draft(draft, confirm=True))
    _DRAFT_HANDLES.pop(draft_id, None)
    return {
        "sent": True,
        "message_id": update.source_message_id,
        "folder_id": update.source_folder_id,
        "retained_draft_ids": list(update.retained_draft_ids),
        "delivery_confirmed": update.delivery_confirmed,
    }


def discard_mail_draft(draft_id: DraftId) -> dict:
    """Discard a draft created in this session by moving it to the Trash folder.

    The draft is recoverable from Trash ('Deleted Messages') afterwards; it is
    not permanently deleted. Confirm with the user that they want to abandon
    this draft first. Returns the moved draft's id and destination folder.
    """
    mail = _mail()
    draft = _draft_or_fail(mail, draft_id)
    trash = _named_folder(mail, TRASH_FOLDER_NAME)
    update = _run(lambda: mail.discard_draft(draft, trash))
    _DRAFT_HANDLES.pop(draft_id, None)
    return {
        "discarded": update.source_message_id,
        "moved_to": update.destination_folder_id,
    }


def update_mail_messages(
        message_ids: Annotated[list[str], Field(
            description=(
                "Message IDs from get_mail_messages or read_mail_message. Each "
                "message is found across all folders."
            ),
        )],
        read: Annotated[bool | None, Field(
            description="True to mark the messages read, false to mark them unread. Null leaves it unchanged.",
        )] = None,
        flagged: Annotated[bool | None, Field(
            description="True to flag the messages, false to unflag them. Null leaves it unchanged.",
        )] = None,
        move_to_folder: Annotated[str | None, Field(
            description=(
                "Folder ID from get_mail_folders to move the messages into. "
                "Junk and Drafts are not valid destinations. Null for no move."
            ),
        )] = None,
        delete: Annotated[bool, Field(
            description=(
                "True moves the messages to Trash ('Deleted Messages'), where the "
                "user can still recover them — a real delete, not permanent "
                "destruction."
            ),
        )] = False,
) -> list[MailUpdateDict]:
    """Mark, flag, move or trash several messages in one call.

    Pass at least one change: read, flagged, move_to_folder or delete. Flag
    changes are applied first, then the move; moving preserves read/flagged
    state. Deleting is a move to Trash and stays recoverable — this tool will
    never destroy a message permanently. This writes to the user's real mail,
    so confirm the messages and the change with them first if anything is
    unclear. Returns one entry per message id with what changed, or that
    message's error; other messages still succeed when one fails. A moved
    message's id can change afterwards — re-list it before more changes.
    """
    if not message_ids:
        raise ToolError("message_ids must name at least one message.")
    if read is None and flagged is None and move_to_folder is None and not delete:
        raise ToolError(
            "Nothing to do: pass read, flagged, move_to_folder or delete."
        )
    if delete and move_to_folder:
        raise ToolError("delete and move_to_folder can't be combined.")
    mail = _mail()
    destination = (
        _folder_or_fail(mail, move_to_folder) if move_to_folder else None
    )
    trash = _named_folder(mail, TRASH_FOLDER_NAME) if delete else None

    results: list[MailUpdateDict] = []
    for message_id in message_ids:
        entry: MailUpdateDict = {
            "id": message_id,
            "changed": False,
            "moved_to": None,
            "deleted": False,
            "error": None,
        }
        try:
            message = _find_message(mail, message_id, None)
            if read is not None:
                _run(lambda m=message: mail.set_read(m, read=read))
            if flagged is not None:
                _run(lambda m=message: mail.set_flagged(m, flagged=flagged))
            target = trash if delete else destination
            if target is not None:
                if message.folder.id == target.id:
                    if delete:
                        raise ToolError(
                            "Message is already in Trash; permanent deletion is "
                            "deliberately not supported."
                        )
                    raise ToolError("Message is already in that folder.")
                _run(lambda m=message, t=target: mail.move(m, t))
                entry["moved_to"] = target.id
                entry["deleted"] = delete
            entry["changed"] = True
        except ToolError as error:
            entry["error"] = str(error)
        results.append(entry)
    return results


def manage_mail_folder(
        action: Annotated[Literal["create", "rename", "delete"], Field(
            description="'create', 'rename' or 'delete'.",
        )],
        folder_id: Annotated[str | None, Field(
            description="Folder ID from get_mail_folders. Required for 'rename' and 'delete'.",
        )] = None,
        new_name: Annotated[str | None, Field(
            description="The folder's display name. Required for 'create' and 'rename'.",
        )] = None,
        parent_folder_id: Annotated[str | None, Field(
            description=(
                "For 'create': folder ID to create the new folder inside, or "
                "null for a top-level folder."
            ),
        )] = None,
) -> dict:
    """Create, rename or delete a custom iCloud Mail folder.

    Only custom folders can be renamed or deleted — system folders (Inbox,
    Drafts, Trash, Sent, Junk, Archive) can't. 'delete' removes the folder
    permanently rather than moving it to Trash; if it still contains messages
    they are deleted with it, and subfolders must be deleted first. Always
    confirm with the user which folder to delete before calling. 'create'
    returns the new folder's details; 'rename' the renamed folder's;
    'delete' a confirmation with 'permanent': true.
    """
    mail = _mail()
    if action == "create":
        if not new_name or not new_name.strip():
            raise ToolError("new_name is required to create a folder.")
        parent = _folder_or_fail(mail, parent_folder_id) if parent_folder_id else None
        return folder_to_dict(_run(lambda: mail.create_folder(new_name, parent=parent)))
    if not folder_id:
        raise ToolError(f"folder_id is required to {action} a folder.")
    folder = _folder_or_fail(mail, folder_id)
    if action == "rename":
        if not new_name or not new_name.strip():
            raise ToolError("new_name is required to rename a folder.")
        return folder_to_dict(_run(lambda: mail.rename_folder(folder, new_name)))
    update = _run(lambda: mail.delete_folder(folder, confirm=True, allow_nonempty=True))
    return {"deleted": update.folder_id, "permanent": update.permanent}


TOOLS = (
    get_mail_folders,
    get_mail_messages,
    read_mail_message,
    download_mail_attachment,
    create_mail_draft,
    edit_mail_draft,
    send_mail_draft,
    discard_mail_draft,
    update_mail_messages,
    manage_mail_folder,
)


def register(mcp) -> None:
    """Register this feature's tools on an MCP server."""
    for tool in TOOLS:
        mcp.tool()(tool)
