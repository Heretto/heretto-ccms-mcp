"""The API token in the system keychain, so no settings file has to hold it.

The keychain is the macOS Keychain, the Windows Credential Manager, or on Linux
the Secret Service (GNOME Keyring or KWallet, which need a desktop session).
The server uses it only when HERETTO_API_TOKEN isn't set.

    heretto-ccms-mcp store-token    store the token (asks for it, hidden)
    heretto-ccms-mcp forget-token   remove it
"""

from __future__ import annotations

import getpass
import sys
from typing import Optional

from .config import ConfigError

SERVICE = "heretto-ccms-mcp"
COMMANDS = ("store-token", "forget-token")

NO_KEYCHAIN = (
    "There's no system keychain available here. On Linux it needs a desktop "
    "session with GNOME Keyring or KWallet running; over SSH, in a container or "
    "in WSL there usually isn't one. Put HERETTO_API_TOKEN in a settings file "
    "only you can read instead."
)


class KeychainError(ConfigError):
    """The system keychain can't be used."""


def _entry(base_url: str, account: str) -> str:
    """The keychain entry's user name: one per account on one Heretto."""
    return f"{account.strip().lower()} @ {base_url.rstrip('/').lower()}"


def _keyring():
    import keyring
    import keyring.errors

    return keyring, keyring.errors


# keyring's backends, by module, as people know them.
STORE_NAMES = {
    "keyring.backends.macOS": "macOS Keychain",
    "keyring.backends.Windows": "Windows Credential Manager",
    "keyring.backends.SecretService": "Secret Service: GNOME Keyring or KWallet",
    "keyring.backends.kwallet": "KWallet",
    "keyring.backends.libsecret": "Secret Service: GNOME Keyring or KWallet",
}


def _store_name(backend) -> str:
    module = type(backend).__module__
    return STORE_NAMES.get(module, f"{module}.{type(backend).__name__}")


def load_token(base_url: str, account: str) -> Optional[str]:
    keyring, errors = _keyring()
    try:
        return keyring.get_password(SERVICE, _entry(base_url, account))
    except errors.KeyringError as e:
        raise KeychainError(f"{NO_KEYCHAIN} ({type(e).__name__})") from None


def store_token(base_url: str, account: str, token: str) -> str:
    """Store the token; return where it went, for the user."""
    keyring, errors = _keyring()
    try:
        keyring.set_password(SERVICE, _entry(base_url, account), token)
        return _store_name(keyring.get_keyring())
    except errors.KeyringError as e:
        raise KeychainError(f"{NO_KEYCHAIN} ({type(e).__name__})") from None


def forget_token(base_url: str, account: str) -> bool:
    """Remove the token; False if none was stored."""
    keyring, errors = _keyring()
    try:
        keyring.delete_password(SERVICE, _entry(base_url, account))
    except errors.PasswordDeleteError:
        return False
    except errors.KeyringError as e:
        raise KeychainError(f"{NO_KEYCHAIN} ({type(e).__name__})") from None
    return True


def _account(ask) -> tuple[str, str, bool]:
    """Which account: from the settings if they're complete, else asked.

    Returns the Heretto address, the account, and whether the settings still
    set HERETTO_API_TOKEN (which would be used instead of the keychain)."""
    from .config import read_settings

    try:
        settings = read_settings()
        return (
            settings.base_url,
            settings.heretto_account,
            bool(settings.heretto_api_token),
        )
    except ConfigError:
        pass
    org = ask("Organization (acme in acme.heretto.com): ").strip()
    address = ask("Heretto address (press Enter if it's https://<org>.heretto.com): ")
    account = ask("Account email: ").strip()
    if not org or not account:
        raise ConfigError("The organization and account are needed")
    base_url = address.strip() or f"https://{org}.heretto.com"
    return base_url, account, False


def main(args: list[str], ask=input, ask_secret=getpass.getpass, out=print) -> int:
    command = args[0] if args else None
    if command not in COMMANDS or len(args) > 1:
        out(f"Usage: heretto-ccms-mcp [{' | '.join(COMMANDS)}]")
        return 2
    try:
        base_url, account, in_settings = _account(ask)
        out(f"Account: {account}\nHeretto: {base_url}")
        if command == "forget-token":
            if forget_token(base_url, account):
                out("Removed the API token from the system keychain.")
            else:
                out("No API token was stored for this account.")
            return 0
        token = ask_secret("API token (it isn't shown as you type or paste): ")
        token = token.strip()
        if not token:
            out("Nothing stored: no token was entered.")
            return 1
        where = store_token(base_url, account, token)
        out(f"Stored the API token in the {where}.")
        if in_settings:
            out(
                "HERETTO_API_TOKEN is still set in your settings, and it's used "
                "instead of the keychain. Remove it from your settings file and "
                "MCP configuration."
            )
        return 0
    except ConfigError as e:
        out(str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
