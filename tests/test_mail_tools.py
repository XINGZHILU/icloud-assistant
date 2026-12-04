"""Mail tools, called through MCP against a fake iCloud Mail service."""
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pyicloud.services.mail import (
    MailBody,
    MailDraft,
    MailDraftAttachment,
    MailFolder,
    MailFolderDeletion,
    MailMessage,
    MailMessagePage,
    MailMoveUpdate,
    MailPreview,
    MailSearchHit,
    MailSearchPage,
    MailSendUpdate,
    MailSender,
    MailThreadPage,
)
from pyicloud.services.mail._draft_models import DraftAttachmentReference
from pyicloud.services.mail._thread_models import MailDraftThreading
from pyicloud.services.mail.models import MailBodyPart, MailboxReference, MailPart

import icloud_assistant.mail.tools as mail_tools
from conftest import ToolCallError

pytestmark = pytest.mark.anyio


def make_folder(fid, name, validity=100, count=None):
    return MailFolder(
        identifier=fid, name=name, uidValidity=validity, messageCount=count
    )


def make_part(pid, content_type="text/plain", filename=None, attach=False,
              size=None, drop=False):
    fields = {
        "partId": pid, "contentType": content_type, "fileName": filename,
        "attach": attach, "size": size,
    }
    if drop:
        fields["mailDropStreamingUrl"] = (
            "https://cvws.icloud-content.com/B/blob?"
            "ckc=com.apple.largeattachment&ckz=Apple-Webmail&e=9999999999&o=x&a=y&k=z&s=w"
        )
        fields["expirationDate"] = 9999999999000
    return MailPart(**fields)


class FakeMailService:
    """An in-memory stand-in for pyicloud's MailService."""

    def __init__(self):
        self.all_folders = [
            make_folder("mbx-inbox", "Inbox", count=0),
            make_folder("mbx-drafts", "Drafts", count=0),
            make_folder("mbx-trash", "Deleted Messages", count=0),
            make_folder("mbx-sent", "Sent Messages", count=0),
            make_folder("mbx-custom", "Receipts", count=0),
        ]
        self.store: dict[str, list[MailMessage]] = {}
        self.unread: set[str] = set()
        self.flagged: set[str] = set()
        self.bodies: dict[str, dict] = {}
        self.blobs: dict[tuple[str, str], bytes] = {}
        self.drafts: dict[str, MailDraft] = {}
        self.deleted_folder_ids: list[str] = []
        self._next_uid = 500

    def _folder(self, folder_id):
        return next(f for f in self.all_folders if f.id == folder_id)

    def add_message(self, folder_id="mbx-inbox", uid=None, message_id=None,
                    subject="", sender="Someone <someone@example.com>", to=None,
                    thread_id=None, text=None, html=None, headers="",
                    attachments=(), unread=False, flagged=False,
                    internal_date=1_700_000_000, preview_id="prev-1"):
        uid = uid if uid is not None else self._new_uid()
        message_id = message_id or f"{folder_id}-msg-{uid}"
        parts = []
        if text is not None:
            parts.append(make_part("1", "text/plain"))
        if html is not None:
            parts.append(make_part("2", "text/html"))
        for index, (filename, content_type, _blob) in enumerate(attachments, start=3):
            parts.append(make_part(str(index), content_type, filename,
                                   attach=True, size=len(_blob)))
        message = MailMessage(
            identifier=message_id, uid=uid,
            mboxRef={"id": folder_id},
            appleThrid=thread_id,
            previewId=preview_id,
            subject=subject,
            **{"from": sender},
            to=to,
            flags=0,
            stateInternalDate=internal_date,
            rfc822Size=100,
            hasAttachment=bool(attachments),
            parts=parts,
            folder=self._folder(folder_id),
        )
        self.store.setdefault(folder_id, []).append(message)
        self.bodies[message_id] = {"headers": headers, "text": text, "html": html}
        for index, (filename, _ct, blob) in enumerate(attachments, start=3):
            self.blobs[(message_id, str(index))] = blob
        if unread:
            self.unread.add(message_id)
        if flagged:
            self.flagged.add(message_id)
        return message

    def _new_uid(self):
        self._next_uid += 1
        return self._next_uid

    # --- reads ---------------------------------------------------------------

    def folders(self):
        return list(self.all_folders)

    def draft_folder(self):
        return self._folder("mbx-drafts")

    def senders(self):
        return [MailSender(address="me@icloud.com", display_name="Me")]

    def messages(self, folder, *, limit=50):
        found = sorted(
            self.store.get(folder.id, []), key=lambda m: m.uid, reverse=True
        )
        return MailMessagePage(messages=found[:limit], limit=limit)

    def message(self, folder, message_id):
        return next(
            (m for m in self.store.get(folder.id, []) if m.id == message_id),
            None,
        )

    def message_by_uid(self, folder, uid):
        return next(
            (m for m in self.store.get(folder.id, []) if m.uid == uid), None
        )

    def iter_filtered_messages(self, folder, *, filter_by, page_size=50, max_pages=10000):
        wanted = self.unread if filter_by == "unread" else self.flagged
        for message in sorted(
            self.store.get(folder.id, []), key=lambda m: m.uid, reverse=True
        ):
            if message.id in wanted:
                yield message

    def search(self, folder, text, *, field="all", limit=50):
        hits = [
            MailSearchHit(
                identifier=m.thread_id or m.id,
                subject=m.subject,
                preview="snippet",
                count=1,
            )
            for m in self.store.get(folder.id, [])
            if text.casefold() in (m.subject or "").casefold()
        ]
        return MailSearchPage(results=hits[:limit], limit=limit)

    def thread_messages(self, folder, thread_id, *, limit=50):
        members = [
            m for m in self.store.get(folder.id, [])
            if m.thread_id == thread_id
        ]
        return MailThreadPage(thread_id=thread_id, messages=members[:limit], limit=limit)

    def preview(self, message):
        return MailPreview(
            message_id=message.id, folder=message.folder, uid=message.uid,
            text="a snippet",
        )

    def body(self, message):
        data = self.bodies.get(message.id)
        if data is None or (data["text"] is None and data["html"] is None):
            raise ValueError("Message has no supported text body parts")
        parts = []
        if data["text"] is not None:
            parts.append(MailBodyPart(guid="1", content=data["text"]))
        if data["html"] is not None:
            parts.append(MailBodyPart(guid="2", content=data["html"]))
        return MailBody(
            guid=f"message:{message.folder.name}/{message.uid}",
            longHeader=data["headers"],
            contentType="text/plain" if data["text"] else "text/html",
            parts=parts,
        )

    @contextmanager
    def attachment(self, message, part_id):
        yield iter([self.blobs[(message.id, part_id)]])

    @contextmanager
    def mail_drop_attachment(self, message, part_index, *, max_bytes=104857600):
        part = message.parts[part_index - 1]
        yield iter([self.blobs[(message.id, part.id)]])

    # --- draft writes ---------------------------------------------------------

    def upload_draft_attachment(self, data, *, filename, content_type):
        guid = f"cachedpart:{uuid4()}"
        root = "https://mail.example"
        url = (
            f"{root}/mailws2/v1/message/part?guid={guid}&code=base64"
            f"&name={filename}&type={content_type}"
        )
        return MailDraftAttachment(
            account_id="123",
            service_root=root,
            reference=DraftAttachmentReference(
                guid=guid, contentID=guid, name=filename, url=url,
                size=len(data), mailDropExpirationDate=None,
                isMailDropThumbnail=False, datatype=content_type,
            ),
        )

    def _save_draft(self, sender, subject, text, html, to, cc, bcc,
                    attachments, threading):
        folder = self._folder("mbx-drafts")
        uid = self._new_uid()
        message_id = f"mbx-drafts-msg-{uid}"
        message = MailMessage(
            identifier=message_id, uid=uid, mboxRef={"id": folder.id},
            subject=subject, **{"from": sender},
            to=", ".join(to) or None,
            flags=0, stateInternalDate=1_700_000_001,
            hasAttachment=bool(attachments),
            parts=[make_part("1", "text/plain")],
            folder=folder,
        )
        self.store.setdefault(folder.id, []).append(message)
        self.bodies[message_id] = {"headers": "", "text": text, "html": html or None}
        draft = MailDraft(
            message=message,
            sender=MailSender(address=sender),
            to=tuple(to), cc=tuple(cc), bcc=tuple(bcc),
            attachments=tuple(attachments),
            threading=threading,
            retained_drafts=(),
        )
        self.drafts[message_id] = draft
        return draft

    def create_draft(self, *, sender, subject="", text="", html="", to=(), cc=(),
                     bcc=(), attachments=()):
        return self._save_draft(sender, subject, text, html, to, cc, bcc,
                                attachments, None)

    def create_reply_draft(self, message, *, sender, to, text, html="", cc=(),
                           bcc=(), attachments=()):
        subject = message.subject or ""
        if not subject.casefold().startswith("re:"):
            subject = "Re: " + subject
        threading = MailDraftThreading(
            mode="reply", references=("<src@example.com>",),
            in_reply_to=("<src@example.com>",),
        )
        return self._save_draft(sender, subject, text, html, to, cc, bcc,
                                attachments, threading)

    def create_forward_draft(self, message, *, sender, to, text, html="", cc=(),
                             bcc=(), attachments=(), include_original_attachments=True):
        subject = message.subject or ""
        if not subject.casefold().startswith("fwd:"):
            subject = "Fwd: " + subject
        threading = MailDraftThreading(
            mode="forward", references=("<src@example.com>",),
        )
        return self._save_draft(sender, subject, text, html, to, cc, bcc,
                                attachments, threading)

    def check_draft(self, draft):
        return draft.message

    def edit_draft(self, draft, *, subject, text, html, to=None, cc=None,
                   bcc=None, attachments=None):
        saved = self._save_draft(
            draft.sender.address, subject, text, html,
            draft.to if to is None else to,
            draft.cc if cc is None else cc,
            draft.bcc if bcc is None else bcc,
            draft.attachments if attachments is None else attachments,
            draft.threading,
        )
        old = self.message_by_uid(self._folder("mbx-drafts"), draft.message.uid)
        if old is not None:
            self.store["mbx-drafts"].remove(old)
        return saved

    def send_draft(self, draft, *, confirm=False):
        if confirm is not True:
            raise ValueError("Sending requires confirm=True")
        self.store["mbx-drafts"] = [
            m for m in self.store["mbx-drafts"] if m.id != draft.message.id
        ]
        self.drafts.pop(draft.message.id, None)
        return MailSendUpdate(
            source_message_id=draft.message.id,
            source_folder_id="mbx-drafts",
            source_uid=draft.message.uid,
            retained_draft_ids=(),
        )

    def discard_draft(self, draft, trash):
        moved = draft.message.model_copy(
            update={"folder": trash, "mailbox": MailboxReference(id=trash.id)}
        )
        self.store["mbx-drafts"] = [
            m for m in self.store["mbx-drafts"] if m.id != draft.message.id
        ]
        self.store.setdefault(trash.id, []).append(moved)
        self.drafts.pop(draft.message.id, None)
        return MailMoveUpdate(
            source_message_id=draft.message.id,
            source_folder_id="mbx-drafts",
            destination_folder_id=trash.id,
        )

    # --- message/folder writes -------------------------------------------------

    def set_read(self, message, *, read):
        self.unread.discard(message.id) if read else self.unread.add(message.id)
        return SimpleNamespace(message_id=message.id, flag="seen", enabled=read)

    def set_flagged(self, message, *, flagged):
        self.flagged.add(message.id) if flagged else self.flagged.discard(message.id)
        return SimpleNamespace(message_id=message.id, flag="flagged", enabled=flagged)

    def move(self, message, destination):
        if destination.name in {"Junk", "Drafts"}:
            raise ValueError("unsupported destination")
        moved = message.model_copy(
            update={
                "folder": destination,
                "mailbox": MailboxReference(id=destination.id),
            }
        )
        for folder_id, items in self.store.items():
            self.store[folder_id] = [m for m in items if m.id != message.id]
        self.store.setdefault(destination.id, []).append(moved)
        return MailMoveUpdate(
            source_message_id=message.id,
            source_folder_id=message.folder.id,
            destination_folder_id=destination.id,
        )

    def create_folder(self, name, *, parent=None):
        folder = make_folder(f"mbx-{uuid4().hex[:8]}", name)
        self.all_folders.append(folder)
        return folder

    def rename_folder(self, folder, name):
        renamed = make_folder(folder.id, name)
        self.all_folders = [
            renamed if f.id == folder.id else f for f in self.all_folders
        ]
        return renamed

    def delete_folder(self, folder, *, confirm, allow_nonempty=False):
        if confirm is not True:
            raise ValueError("confirm required")
        self.all_folders = [f for f in self.all_folders if f.id != folder.id]
        self.deleted_folder_ids.append(folder.id)
        return MailFolderDeletion(folder_id=folder.id)


@pytest.fixture
def mail(monkeypatch) -> FakeMailService:
    """Fake iCloud Mail, wired in wherever the tools call login()."""
    mail_tools._DRAFT_HANDLES.clear()
    fake = FakeMailService()
    api = SimpleNamespace(mail=fake)
    monkeypatch.setattr(mail_tools, "login", lambda: api)
    return fake


# --- get_mail_folders ---------------------------------------------------------

async def test_folders_list_roles_counts_and_drafts_marker(call, mail):
    mail.add_message()

    folders = await call("get_mail_folders")

    by_name = {f["name"]: f for f in folders}
    assert by_name["Inbox"]["role"] == "inbox"
    assert by_name["Deleted Messages"]["role"] == "trash"
    assert by_name["Sent Messages"]["role"] == "sent"
    assert by_name["Receipts"]["role"] is None
    assert by_name["Drafts"]["is_drafts"] is True
    assert by_name["Inbox"]["id"] == "mbx-inbox"


# --- get_mail_messages ---------------------------------------------------------

async def test_messages_default_to_the_inbox(call, mail):
    mail.add_message(subject="Newest", uid=9, unread=True, flagged=True)
    mail.add_message(subject="Oldest", uid=8)
    mail.add_message(folder_id="mbx-custom", subject="Elsewhere")

    messages = await call("get_mail_messages")

    assert [m["subject"] for m in messages] == ["Newest", "Oldest"]
    assert messages[0]["read"] is False
    assert messages[0]["flagged"] is True
    assert messages[1]["read"] is True
    assert messages[1]["flagged"] is False
    assert messages[0]["folder_id"] == "mbx-inbox"


async def test_messages_unread_and_flagged_filters(call, mail):
    mail.add_message(subject="Unread only", unread=True)
    mail.add_message(subject="Flagged only", flagged=True)
    mail.add_message(subject="Both", unread=True, flagged=True)
    mail.add_message(subject="Neither")

    unread = await call("get_mail_messages", unread_only=True)
    flagged = await call("get_mail_messages", flagged_only=True)
    both = await call("get_mail_messages", unread_only=True, flagged_only=True)

    assert sorted(m["subject"] for m in unread) == ["Both", "Unread only"]
    assert sorted(m["subject"] for m in flagged) == ["Both", "Flagged only"]
    assert [m["subject"] for m in both] == ["Both"]
    assert unread[0]["read"] is False


async def test_messages_search_expands_threads(call, mail):
    mail.add_message(subject="Holiday plans", thread_id="thr-1", sender="a@x.com")
    mail.add_message(subject="Re: Holiday plans", thread_id="thr-1", sender="b@x.com")
    mail.add_message(subject="Shopping list")

    messages = await call("get_mail_messages", query="holiday")

    assert sorted(m["subject"] for m in messages) == ["Holiday plans", "Re: Holiday plans"]
    assert messages[0]["preview"] == "snippet"


async def test_messages_sender_filter(call, mail):
    mail.add_message(subject="One", sender="Alice <a@x.com>")
    mail.add_message(subject="Two", sender="Bob <b@x.com>")

    messages = await call("get_mail_messages", sender="alice")

    assert [m["subject"] for m in messages] == ["One"]


async def test_messages_unknown_folder(call, mail):
    with pytest.raises(ToolCallError, match="get_mail_folders"):
        await call("get_mail_messages", folder_id="mbx-nope")


# --- read_mail_message ---------------------------------------------------------

async def test_read_message_returns_body_attachments_and_thread(call, mail):
    first = mail.add_message(
        subject="Report", text="plain body", html="<p>hi</p>",
        headers="From: a@x.com", thread_id="thr-9",
        attachments=[("report.pdf", "application/pdf", b"PDF")],
    )
    mail.add_message(subject="Re: Report", thread_id="thr-9", text="follow-up")

    detail = await call("read_mail_message", message_id=first.id, include_thread=True)

    assert detail["text"] == "plain body"
    assert detail["html"] == "<p>hi</p>"
    assert detail["headers"] == "From: a@x.com"
    assert detail["preview"] == "a snippet"
    assert detail["attachments"] == [
        {"index": 3, "part_id": "3", "filename": "report.pdf",
         "content_type": "application/pdf", "size": 3, "mail_drop": False}
    ]
    assert len(detail["thread"]) == 2


async def test_read_message_finds_it_across_folders(call, mail):
    message = mail.add_message(folder_id="mbx-custom", subject="Away")

    detail = await call("read_mail_message", message_id=message.id)

    assert detail["folder"] == "Receipts"


async def test_read_unknown_message(call, mail):
    with pytest.raises(ToolCallError, match="get_mail_messages"):
        await call("read_mail_message", message_id="no-such-id")


# --- download_mail_attachment ---------------------------------------------------

async def test_download_attachment_writes_file(call, mail, tmp_path):
    message = mail.add_message(
        attachments=[("report.pdf", "application/pdf", b"PDF-BYTES")],
    )
    target = tmp_path / "out.pdf"

    result = await call(
        "download_mail_attachment", message_id=message.id,
        part_index=1, path=str(target),
    )

    assert target.read_bytes() == b"PDF-BYTES"
    assert result["filename"] == "report.pdf"
    assert result["bytes_written"] == 9


async def test_download_attachment_refuses_overwrite_and_wrong_index(call, mail, tmp_path):
    message = mail.add_message(text="a body", attachments=[("a.txt", "text/plain", b"x")])
    existing = tmp_path / "existing.bin"
    existing.write_bytes(b"taken")

    with pytest.raises(ToolCallError, match="already exists"):
        await call("download_mail_attachment", message_id=message.id,
                   part_index=2, path=str(existing))
    with pytest.raises(ToolCallError, match="not an attachment"):
        await call("download_mail_attachment", message_id=message.id,
                   part_index=1, path=str(tmp_path / "new.bin"))


# --- drafts ---------------------------------------------------------------------

async def test_create_new_draft(call, mail):
    draft = await call(
        "create_mail_draft",
        to=["them@example.com"], subject="Hi", body="Hello there",
        cc=["copy@example.com"],
    )

    assert draft["sender"] == "me@icloud.com"
    assert draft["to"] == ["them@example.com"]
    assert draft["cc"] == ["copy@example.com"]
    assert mail.drafts[draft["draft_id"]].message.subject == "Hi"


async def test_create_reply_draft_defaults_to_the_sender(call, mail):
    source = mail.add_message(
        subject="Lunch?", sender="Alice <alice@example.com>", text="Fancy lunch?",
    )

    draft = await call(
        "create_mail_draft", mode="reply", message_id=source.id,
        body="Yes please",
    )

    assert draft["to"] == ["alice@example.com"]
    assert draft["subject"] == "Re: Lunch?"


async def test_create_forward_draft(call, mail):
    source = mail.add_message(subject="Invoice")

    draft = await call(
        "create_mail_draft", mode="forward", message_id=source.id,
        to=["other@example.com"], body="FYI",
    )

    assert draft["subject"] == "Fwd: Invoice"


async def test_reply_without_message_id_fails(call, mail):
    with pytest.raises(ToolCallError, match="message_id"):
        await call("create_mail_draft", mode="reply", body="x")


async def test_edit_draft_changes_only_given_fields(call, mail):
    created = await call(
        "create_mail_draft", to=["a@example.com"], subject="Old", body="keep me",
    )

    edited = await call("edit_mail_draft", draft_id=created["draft_id"], subject="New")

    saved = mail.drafts[edited["draft_id"]]
    assert saved.message.subject == "New"
    assert saved.to == ("a@example.com",)
    assert mail.bodies[edited["draft_id"]]["text"] == "keep me"


async def test_send_draft(call, mail):
    created = await call("create_mail_draft", to=["a@example.com"], body="hi")

    sent = await call("send_mail_draft", draft_id=created["draft_id"])

    assert sent["sent"] is True
    assert sent["message_id"] == created["draft_id"]
    assert created["draft_id"] not in mail.drafts


async def test_discard_draft_moves_it_to_trash(call, mail):
    created = await call("create_mail_draft", to=["a@example.com"], body="hi")

    result = await call("discard_mail_draft", draft_id=created["draft_id"])

    assert result["moved_to"] == "mbx-trash"
    assert [m.id for m in mail.store["mbx-trash"]] == [created["draft_id"]]


async def test_unknown_draft_id_fails(call, mail):
    for tool in ("edit_mail_draft", "send_mail_draft", "discard_mail_draft"):
        with pytest.raises(ToolCallError, match="create_mail_draft"):
            await call(tool, draft_id="made-up")


async def test_draft_with_local_attachment(call, mail, tmp_path):
    attachment = tmp_path / "notes.txt"
    attachment.write_bytes(b"attachment bytes")

    draft = await call(
        "create_mail_draft", to=["a@example.com"], body="see attached",
        attachments=[str(attachment)],
    )

    saved = mail.drafts[draft["draft_id"]]
    assert saved.attachments[0].reference.name == "notes.txt"
    assert draft["attachments"] == ["notes.txt"]


# --- update_mail_messages ---------------------------------------------------------

async def test_update_marks_flags_and_moves(call, mail):
    message = mail.add_message(subject="File me", unread=True)

    result = await call(
        "update_mail_messages", message_ids=[message.id],
        read=True, flagged=True, move_to_folder="mbx-custom",
    )

    assert result == [{
        "id": message.id, "changed": True, "moved_to": "mbx-custom",
        "deleted": False, "error": None,
    }]
    assert message.id not in mail.unread
    assert message.id in mail.flagged
    assert [m.id for m in mail.store["mbx-custom"]] == [message.id]


async def test_update_delete_moves_to_trash(call, mail):
    message = mail.add_message(subject="Bin me")
    keep = mail.add_message(subject="Keep me")

    result = await call("update_mail_messages", message_ids=[message.id], delete=True)

    assert result[0]["deleted"] is True
    assert result[0]["moved_to"] == "mbx-trash"
    assert [m.id for m in mail.store["mbx-trash"]] == [message.id]
    assert keep.id in {m.id for m in mail.store["mbx-inbox"]}


async def test_update_reports_each_message(call, mail):
    message = mail.add_message(subject="Real")

    result = await call(
        "update_mail_messages", message_ids=[message.id, "ghost-id"], read=True,
    )

    assert result[0]["changed"] is True
    assert result[1]["changed"] is False
    assert "not found" in result[1]["error"]


async def test_update_without_changes_fails(call, mail):
    with pytest.raises(ToolCallError, match="Nothing to do"):
        await call("update_mail_messages", message_ids=["x"])


async def test_delete_message_already_in_trash(call, mail):
    message = mail.add_message(folder_id="mbx-trash")

    result = await call("update_mail_messages", message_ids=[message.id], delete=True)

    assert result[0]["changed"] is False
    assert "already in Trash" in result[0]["error"]


# --- manage_mail_folder ------------------------------------------------------------

async def test_folder_create_rename_delete(call, mail):
    created = await call("manage_mail_folder", action="create", new_name="Trips")

    assert created["name"] == "Trips"
    assert created["role"] is None

    renamed = await call(
        "manage_mail_folder", action="rename",
        folder_id=created["id"], new_name="Holidays",
    )
    assert renamed["name"] == "Holidays"
    assert renamed["id"] == created["id"]

    deleted = await call(
        "manage_mail_folder", action="delete", folder_id=created["id"],
    )
    assert deleted == {"deleted": created["id"], "permanent": True}
    assert mail.deleted_folder_ids == [created["id"]]


async def test_folder_actions_validate_arguments(call, mail):
    with pytest.raises(ToolCallError, match="new_name is required"):
        await call("manage_mail_folder", action="create")
    with pytest.raises(ToolCallError, match="folder_id is required"):
        await call("manage_mail_folder", action="delete")
    with pytest.raises(ToolCallError, match="get_mail_folders"):
        await call("manage_mail_folder", action="rename", folder_id="mbx-nope", new_name="x")
