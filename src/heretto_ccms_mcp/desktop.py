"""Start the server from the Claude Desktop extension (desktop-extension/).

Claude Desktop passes every settings-form field as an environment variable,
blank when the user left it empty. The server refuses a setting that is set but
empty, so blank form fields are dropped here. The form's two switches are
turned into the server's own settings.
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
)

# Settings that only matter when changes are allowed.
WRITE_VARIABLES = ("HERETTO_WRITE_PATHS", "HERETTO_AGENT_ID")


def _blank(value: str) -> bool:
    # An unfilled optional field can arrive as its unsubstituted placeholder.
    return not value.strip() or value.startswith("${user_config.")


def prepare_env(env) -> None:
    """Turn the settings form's values into the server's settings, in place."""
    for name in FORM_VARIABLES:
        if name in env and _blank(env[name]):
            del env[name]
    allow_changes = env.pop("DESKTOP_ALLOW_CHANGES", "") == "true"
    beta = env.pop("DESKTOP_BETA_TOOLS", "") == "true"
    if allow_changes:
        env["HERETTO_ACCESS"] = "write"
    else:
        for name in WRITE_VARIABLES:
            env.pop(name, None)
    if beta:
        from .server import BETA_TOOLS

        env["HERETTO_ENABLE_TOOLS"] = ",".join(sorted(BETA_TOOLS))


def run() -> None:
    prepare_env(os.environ)
    from .__main__ import run as start

    start()


if __name__ == "__main__":
    run()
