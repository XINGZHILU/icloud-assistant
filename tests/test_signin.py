"""iCloud sign-in for the Reminders tools: the server never prompts; the terminal command does."""
from types import SimpleNamespace

import pytest
from pyicloud.exceptions import PyiCloudAcceptTermsException, PyiCloudFailedLoginException

import personal_assistant.apple_reminder.client as client
from personal_assistant.app import ToolError

APPLE_ID = "test@example.com"
RIGHT = "right-password"


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("ICLOUD_USER", APPLE_ID)
    monkeypatch.delenv("ICLOUD_PASSWORD", raising=False)
    return monkeypatch


def fake_api(needs_2fa=False):
    api = SimpleNamespace(
        requires_2fa=needs_2fa,
        requires_2sa=False,
        is_trusted_session=not needs_2fa,
        validate_2fa_code=lambda code: code == "123456",
        reminders=SimpleNamespace(lists=lambda: []),
    )
    api.trust_session = lambda: setattr(api, "is_trusted_session", True)
    return api


def fake_connect(api, tried):
    def connect(apple_id, password):
        tried.append(password)
        if password != RIGHT:
            raise PyiCloudFailedLoginException("Invalid email/password combination.")
        return api
    return connect


# --- login(), used by the server -------------------------------------------------

def test_login_without_a_saved_password_asks_for_the_sign_in_command(env):
    with pytest.raises(ToolError, match="personal-assistant-signin"):
        client.login()


def test_login_uses_the_keychain_password(env):
    api = fake_api()
    env.setattr(client, "connect", fake_connect(api, tried := []))
    client.keyring.set_password(client.KEYRING_SERVICE, APPLE_ID, RIGHT)

    assert client.login() is api
    assert tried == [RIGHT]


def test_login_prefers_icloud_password_from_credentials(env):
    env.setenv("ICLOUD_PASSWORD", RIGHT)
    client.keyring.set_password(client.KEYRING_SERVICE, APPLE_ID, "stale")
    env.setattr(client, "connect", fake_connect(fake_api(), tried := []))

    client.login()

    assert tried == [RIGHT]


def test_login_is_reused_between_tool_calls(env):
    env.setenv("ICLOUD_PASSWORD", RIGHT)
    env.setattr(client, "connect", fake_connect(fake_api(), tried := []))

    assert client.login() is client.login()
    assert len(tried) == 1


@pytest.mark.parametrize("api, connect_error, message", [
    (fake_api(needs_2fa=True), None, "two-factor"),
    (None, PyiCloudFailedLoginException("bad password"), "rejected"),
    (None, PyiCloudAcceptTermsException("terms"), "icloud.com"),
])
def test_login_never_prompts_and_explains_what_to_do(env, api, connect_error, message):
    env.setenv("ICLOUD_PASSWORD", RIGHT)

    def connect(apple_id, password):
        if connect_error:
            raise connect_error
        return api

    env.setattr(client, "connect", connect)
    env.setattr("builtins.input", lambda prompt="": pytest.fail("login() must not prompt"))

    with pytest.raises(ToolError, match=message):
        client.login()


# --- sign_in(), the terminal command -----------------------------------------------

def test_sign_in_with_2fa_saves_password_and_trusts_the_session(env, capsys):
    api = fake_api(needs_2fa=True)
    env.setattr(client, "connect", fake_connect(api, tried := []))
    env.setattr(client.getpass, "getpass", lambda prompt: RIGHT)
    env.setattr("builtins.input", lambda prompt: "123456")

    client.sign_in()

    assert api.is_trusted_session
    assert client.keyring.get_password(client.KEYRING_SERVICE, APPLE_ID) == RIGHT
    assert "Signed in" in capsys.readouterr().out


def test_sign_in_asks_again_when_the_saved_password_is_stale(env):
    client.keyring.set_password(client.KEYRING_SERVICE, APPLE_ID, "old-password")
    env.setattr(client, "connect", fake_connect(fake_api(), tried := []))
    env.setattr(client.getpass, "getpass", lambda prompt: RIGHT)

    client.sign_in()

    assert tried == ["old-password", RIGHT]
    assert client.keyring.get_password(client.KEYRING_SERVICE, APPLE_ID) == RIGHT


def test_sign_in_wrong_2fa_code_exits_without_trusting(env):
    api = fake_api(needs_2fa=True)
    env.setattr(client, "connect", fake_connect(api, []))
    env.setattr(client.getpass, "getpass", lambda prompt: RIGHT)
    env.setattr("builtins.input", lambda prompt: "000000")

    with pytest.raises(SystemExit, match="not accepted"):
        client.sign_in()
    assert not api.is_trusted_session


def test_sign_in_wrong_typed_password_exits(env):
    env.setattr(client, "connect", fake_connect(fake_api(), []))
    env.setattr(client.getpass, "getpass", lambda prompt: "typo")

    with pytest.raises(SystemExit, match="rejected"):
        client.sign_in()
