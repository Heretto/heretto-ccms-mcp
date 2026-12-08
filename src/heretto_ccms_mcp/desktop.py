"""Start the server from the Claude Desktop extension (desktop-extension/).

Claude Desktop passes every settings-form field as an environment variable,
blank when the user left it empty. The server refuses a setting that is set but
empty, so blank form fields are dropped here.

The form has only the connection: organization, address, the person's account
and token, and optionally a dedicated agent account.
Everything else comes from the user's settings file (~/.heretto-ccms-mcp/.env),
which the settings page edits ("open Heretto settings" in a chat). An
extension built for a team (build.py --profile) also passes its bundled profile,
the folders or branch the profile needs, and DESKTOP_ALLOW_CHANGES=true: the
profile decides what may change.
"""

import os

# Every variable an extension's manifest may pass (tests check they match).
# Includes both current and deprecated names for backward compatibility.
FORM_VARIABLES = (
    "HERETTO_ORG",
    "HERETTO_BASE_URL",
    "HERETTO_USER",
    "HERETTO_AGENT_ACCOUNT",
    "HERETTO_API_TOKEN",
    # Deprecated names still accepted from older extension manifests.
    "HERETTO_ACCOUNT",
    "HERETTO_ACCOUNTABLE_USER",
    # Team builds only (build.py --profile):
    "HERETTO_PROFILE",
    "HERETTO_WRITE_PATHS",
    "HERETTO_WRITE_BRANCHES",
    "DESKTOP_ALLOW_CHANGES",
)


class FormError(ValueError):
    """The settings form's values contradict each other."""


def _blank(value: str) -> bool:
    # An unfilled optional field can arrive as its unsubstituted placeholder.
    return not value.strip() or value.startswith("${user_config.")


def prepare_env(env) -> str:
    """Drop the form's blank fields, in place. Returns what the extension
    decides about changes: "write" (a team build: its profile decides), or
    "file" (the settings file decides)."""
    for name in FORM_VARIABLES:
        if name in env and _blank(env[name]):
            del env[name]
    allow_changes = env.pop("DESKTOP_ALLOW_CHANGES", "") == "true"
    return "write" if allow_changes else "file"


def run() -> None:
    from . import config

    config.desktop_access = prepare_env(os.environ)
    from .__main__ import run as start

    start()


if __name__ == "__main__":
    run()
