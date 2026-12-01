"""Start the server from the Claude Desktop extension (desktop-extension/).

Claude Desktop passes every settings-form field as an environment variable,
blank when the user left it empty. The server refuses a setting that is set but
empty, so blank form fields are dropped here. The form's switches are
turned into the server's own settings.

The form wins over the user's settings file (~/.heretto-ccms-mcp/.env):
"Allow changes" off is read-only whatever the file says; on, changes are
allowed as the file's policy file or simple variables allow, with
HERETTO_ACCESS taken as write (see config.desktop_access). "Suggestions only"
on turns the mode on; off leaves it to the file.

"Setup" (a built-in profile name or a file's path) or "Setup file" selects a
profile (HERETTO_PROFILE). With one selected, the beta switch is ignored: the
profile decides which beta tools are on.
"""

import os

# Every variable the extension's manifest passes (tests check they match).
FORM_VARIABLES = (
    "HERETTO_ORG",
    "HERETTO_BASE_URL",
    "HERETTO_ACCOUNT",
    "HERETTO_API_TOKEN",
    "HERETTO_WRITE_PATHS",
    "HERETTO_AGENT_ID",
    "HERETTO_STYLE_GUIDE",
    "HERETTO_UPLOAD_DIRS",
    "DESKTOP_ALLOW_CHANGES",
    "DESKTOP_BETA_TOOLS",
    "DESKTOP_SUGGEST_ONLY",
    "HERETTO_PROFILE",
    "DESKTOP_SETUP_FILE",
    "HERETTO_WRITE_BRANCHES",
)

# Settings that only matter when changes are allowed.
WRITE_VARIABLES = ("HERETTO_WRITE_PATHS", "HERETTO_WRITE_BRANCHES", "HERETTO_AGENT_ID")


class FormError(ValueError):
    """The settings form's values contradict each other."""


def _blank(value: str) -> bool:
    # An unfilled optional field can arrive as its unsubstituted placeholder.
    return not value.strip() or value.startswith("${user_config.")


def prepare_env(env) -> str:
    """Turn the settings form's values into the server's settings, in place.
    Returns the access the "Allow changes" switch gives: "write" or "read"."""
    for name in FORM_VARIABLES:
        if name in env and _blank(env[name]):
            del env[name]
    allow_changes = env.pop("DESKTOP_ALLOW_CHANGES", "") == "true"
    beta = env.pop("DESKTOP_BETA_TOOLS", "") == "true"
    suggest_only = env.pop("DESKTOP_SUGGEST_ONLY", "") == "true"
    setup_file = env.pop("DESKTOP_SETUP_FILE", None)
    if setup_file:
        if "HERETTO_PROFILE" in env:
            raise FormError(
                'Choose a setup by name ("Setup") or by file ("Setup file"), not both'
            )
        env["HERETTO_PROFILE"] = setup_file
    if not allow_changes:
        for name in WRITE_VARIABLES:
            env.pop(name, None)
    if suggest_only:
        env["HERETTO_SUGGEST_ONLY"] = "true"
    if beta and "HERETTO_PROFILE" not in env:
        from .server import BETA_TOOLS

        env["HERETTO_ENABLE_TOOLS"] = ",".join(sorted(BETA_TOOLS))
    return "write" if allow_changes else "read"


def run() -> None:
    from . import config

    config.desktop_access = prepare_env(os.environ)
    from .__main__ import run as start

    start()


if __name__ == "__main__":
    run()
