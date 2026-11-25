"""The API token in the system keychain instead of a settings file.

Every test runs against the in-memory keychain from conftest, never the real one.
"""

import keyring
import keyring.errors
import pytest
from keyring.backend import KeyringBackend

from heretto_ccms_mcp import keychain as kc
from heretto_ccms_mcp.config import ConfigError, get_settings

ENTRY = ("heretto-ccms-mcp", "bot@acme.com @ https://acme.heretto.com")


@pytest.fixture
def no_token(monkeypatch):
    """Settings with the organization and account, but no token."""
    monkeypatch.setenv("HERETTO_ENV_FILE", "")
    monkeypatch.setenv("HOME", "/nonexistent")
    monkeypatch.setenv("USERPROFILE", "/nonexistent")
    monkeypatch.setenv("HERETTO_ORG", "acme")
    monkeypatch.setenv("HERETTO_ACCOUNT", "Bot@Acme.com")
    monkeypatch.delenv("HERETTO_API_TOKEN", raising=False)
    monkeypatch.delenv("HERETTO_BASE_URL", raising=False)


def test_the_token_comes_from_the_keychain_when_settings_lack_it(no_token, keychain):
    keychain.entries[ENTRY] = "from-keychain"
    assert get_settings().api_token == "from-keychain"


def test_a_token_in_the_settings_wins_and_the_keychain_isnt_read(
    no_token, keychain, monkeypatch
):
    keychain.entries[ENTRY] = "from-keychain"
    monkeypatch.setenv("HERETTO_API_TOKEN", "from-settings")
    monkeypatch.setattr(kc, "load_token", lambda *a: pytest.fail("keychain read"))
    assert get_settings().api_token == "from-settings"


def test_no_token_anywhere_says_how_to_store_one(no_token):
    with pytest.raises(ConfigError, match="heretto-ccms-mcp store-token"):
        get_settings()


def test_entries_are_per_account_and_heretto(no_token, keychain, monkeypatch):
    keychain.entries[ENTRY] = "acme-token"
    monkeypatch.setenv("HERETTO_BASE_URL", "https://docs.example.com")
    with pytest.raises(ConfigError, match="No API token"):
        get_settings()


class NoKeychain(KeyringBackend):
    """What keyring finds on Linux without a desktop session."""

    priority = 1

    def get_password(self, *args):
        raise keyring.errors.NoKeyringError("no backend")

    set_password = delete_password = get_password


def test_no_keychain_says_to_use_a_private_settings_file(no_token):
    keyring.set_keyring(NoKeychain())
    with pytest.raises(ConfigError, match="settings file only you can read"):
        get_settings()


def run(*args, answers=(), secret="the-token"):
    said = []
    asked = iter(answers)
    code = kc.main(
        list(args),
        ask=lambda prompt: next(asked),
        ask_secret=lambda prompt: secret,
        out=said.append,
    )
    return code, "\n".join(said)


def test_store_token_uses_the_settings_account(no_token, keychain):
    code, said = run("store-token")
    assert code == 0
    assert keychain.entries == {ENTRY: "the-token"}
    assert "the-token" not in said
    assert "bot@acme.com" in said.lower() and "Stored" in said
    assert get_settings().api_token == "the-token"


def test_store_token_asks_for_the_account_without_settings(monkeypatch, keychain):
    monkeypatch.setenv("HERETTO_ENV_FILE", "")
    monkeypatch.setenv("HOME", "/nonexistent")
    for var in ("HERETTO_ORG", "HERETTO_ACCOUNT", "HERETTO_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    code, _ = run(
        "store-token", answers=["acme", "https://docs.example.com/", "Me@Acme.com"]
    )
    assert code == 0
    assert keychain.entries == {
        ("heretto-ccms-mcp", "me@acme.com @ https://docs.example.com"): "the-token"
    }


def test_store_token_warns_when_the_settings_still_set_one(
    no_token, keychain, monkeypatch
):
    monkeypatch.setenv("HERETTO_API_TOKEN", "old")
    code, said = run("store-token")
    assert code == 0 and "still set" in said
    assert "old" not in said.replace("older", "")


def test_an_empty_token_isnt_stored(no_token, keychain):
    code, said = run("store-token", secret="  ")
    assert code == 1 and keychain.entries == {}


def test_forget_token(no_token, keychain):
    keychain.entries[ENTRY] = "x"
    assert run("forget-token")[0] == 0
    assert keychain.entries == {}
    code, said = run("forget-token")
    assert code == 0 and "No API token was stored" in said


def test_store_token_without_a_keychain_explains(no_token):
    keyring.set_keyring(NoKeychain())
    code, said = run("store-token")
    assert code == 1 and "settings file only you can read" in said


@pytest.mark.parametrize("args", [[], ["store-token", "extra"], ["nope"]])
def test_bad_commands_show_usage(args):
    code, said = run(*args)
    assert code == 2 and "Usage" in said


def test_the_server_command_runs_keychain_commands(monkeypatch):
    from heretto_ccms_mcp import __main__

    seen = []
    monkeypatch.setattr("sys.argv", ["heretto-ccms-mcp", "forget-token"])
    monkeypatch.setattr(kc, "main", lambda args: seen.append(args) or 0)
    with pytest.raises(SystemExit) as e:
        __main__.run()
    assert e.value.code == 0 and seen == [["forget-token"]]
