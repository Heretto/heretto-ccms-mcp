"""The settings app: a short-lived local web page for setting up the server.

Claude Desktop's extension form can only show plain text fields, and it can't
ask Heretto anything. This page can: it lists the organization's branches,
searches folders, offers the configured statuses, and checks the settings with
the server's own code before saving them.

It edits the server's own settings file (HERETTO_ENV_FILE, or
~/.heretto-ccms-mcp/.env) and puts a new API token in the system keychain. Other
apps' settings change only when the person clicks to connect one, and the page
names the file first.

Security. The page runs on 127.0.0.1 only, on a random port, and stops after 15
minutes without use. Its address carries a one-time secret in the fragment
(#k=, never sent in a request line or a Referer), which the page swaps once for
a session token. The page keeps the token in its own tab's storage and sends it
in a header on every API call. No cookie is used: cookies aren't scoped by
port, so any other server on 127.0.0.1 would receive one. Every request needs a
Host of exactly 127.0.0.1:<port> (so a web page can't reach it through DNS
rebinding), and a foreign Origin is refused. Responses are never
cached and carry a strict Content-Security-Policy. The token is never sent back
to the page. The model never sees the address: the person opens the page from
the terminal (``heretto-ccms-mcp configure``) or from the chat panel.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import time
import tomllib
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from pydantic import SecretStr, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from . import config as config_module
from . import envfile
from .approvals import ACTIONS, DEFAULT_ACTIONS, RULES, parse_rules
from .client import CredentialsRefused, HerettoCCMSClient
from .config import ConfigError, Settings
from .policy import (
    LEVELS,
    STATUS_RULES,
    Access,
    Policy,
    PolicyError,
    build_policy,
    format_place,
    intersect,
    parse_place,
)

logger = logging.getLogger(__name__)

SERVER_NAME = "heretto-ccms"
SESSION_HEADER = "x-heretto-session"
REFUSED_MESSAGE = (
    "Heretto refused this account and token, so Claude won't try this token "
    "again for 40 minutes (5 refused sign-ins lock the account for 30 minutes). "
    "Check the account, and enter a new token."
)
IDLE_SECONDS = 15 * 60
# The settings this page writes. Everything else in the file is kept as is.
CONNECTION_KEYS = (
    "HERETTO_ORG",
    "HERETTO_BASE_URL",
    "HERETTO_USER",
    "HERETTO_AGENT_ACCOUNT",
)
PLACE_KEYS = (
    "HERETTO_ACCESS",
    "HERETTO_WRITE_BRANCHES",
    "HERETTO_WRITE_PATHS",
    "HERETTO_READ_BRANCHES",
    "HERETTO_READ_PATHS",
)
OPTION_KEYS = (
    "HERETTO_AGENT_ID",
    "HERETTO_SUGGEST_ONLY",
    "HERETTO_OWN_STATUSES",
    "HERETTO_ALLOWED_STATUSES",
    "HERETTO_PROTECT_STATUS",
    "HERETTO_ASK",
    "HERETTO_STATUS_RULES",
    "HERETTO_ASK_STATUSES",
    "HERETTO_STYLE_GUIDE",
    "HERETTO_UPLOAD_DIRS",
    "HERETTO_ENABLE_TOOLS",
    "HERETTO_PUBLISH_SCENARIOS",
)
MANAGED_KEYS = (*CONNECTION_KEYS, "HERETTO_PROFILE", *PLACE_KEYS, *OPTION_KEYS)

PUBLISH_TOOLS = (
    "list_publishing_scenarios",
    "publish",
    "get_publish_job",
    "download_publish_output",
)
# Beta features as people know them: the page's checkbox -> the tools.
BETA_FEATURES = (
    {
        "id": "publishing",
        "label": "Publishing",
        "help": "Publish maps with the scenarios you allow, and check the jobs.",
        "tools": PUBLISH_TOOLS,
    },
    {
        "id": "translation",
        "label": "Translation jobs",
        "help": "Start XLIFF or source package translation jobs for a map.",
        "tools": ("create_localization_job",),
    },
    {
        "id": "topic_comments",
        "label": "Whole-topic comments (experimental)",
        "help": "Comment on a whole topic, also while someone else has it locked. "
        "Heretto's Review panel shows these as “Not in content”.",
        "tools": ("add_topic_comment",),
    },
)

FILE_HEADER = (
    "# Heretto CCMS MCP server settings. Edited by `heretto-ccms-mcp configure`;\n"
    "# your own lines and comments are kept. The API token is in the system\n"
    "# keychain, not here.\n"
)


# Where things are


def env_file_path() -> Path:
    """The settings file the server reads: HERETTO_ENV_FILE, or the default.
    A relative HERETTO_ENV_FILE is refused, as the server refuses it."""
    named = os.environ.get(config_module.ENV_FILE_VARIABLE, "").strip()
    path = Path(named or config_module.DEFAULT_ENV_FILE).expanduser()
    if named and not path.is_absolute():
        raise ConfigError(
            f"{config_module.ENV_FILE_VARIABLE} must name an existing file by "
            f"absolute path: {named}"
        )
    return path


def _environment() -> dict[str, str]:
    """HERETTO_* settings given by the environment (for example Claude
    Desktop's extension form). They win over the file, so the page shows them
    as fixed."""
    return {
        name.upper(): value
        for name, value in os.environ.items()
        if name.upper().startswith("HERETTO_")
        and not name.upper().startswith("HERETTO_TEST_")
        and name.upper()
        not in ("HERETTO_ENV_FILE", "HERETTO_API_TOKEN", "HERETTO_STATE_DIR")
        and value.strip()
    }


def _names(value: Optional[str]) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


# Read as pydantic reads a boolean setting.
_TRUE = {"1", "on", "t", "true", "y", "yes"}


def _truthy(value: Optional[str]) -> bool:
    return (value or "").strip().lower() in _TRUE


def _check_place(place: str) -> None:
    """A place must survive the settings' own syntax: commas separate places
    and a colon starts a level."""
    if "," in place or ":" in place:
        raise PolicyError(
            f"{place}: folder names with commas or colons can't be used in "
            "settings; choose its parent folder"
        )
    try:
        envfile.check_text("A place", place)
    except ValueError:
        raise PolicyError(
            f"{place!r}: a place can't contain line breaks or control characters"
        ) from None


def _is_folder(place: str) -> bool:
    return "/" in place.strip("/")


# The page's form <-> the settings file


def places_from(values: dict[str, str]) -> tuple[list[dict], str]:
    """The page's rows and "everything else" from the settings."""
    rows: dict[str, dict] = {}
    for key in ("HERETTO_WRITE_BRANCHES", "HERETTO_WRITE_PATHS"):
        for entry in _names(values.get(key)):
            try:
                place, level, create = parse_place(entry)
            except PolicyError:
                place, level, create = entry, "edit", True
            rows[place] = {"place": place, "level": level, "create": create}
    reads = _names(values.get("HERETTO_READ_BRANCHES")) + _names(
        values.get("HERETTO_READ_PATHS")
    )
    for place in reads:
        rows.setdefault(place, {"place": place, "level": "view", "create": False})
    access = (values.get("HERETTO_ACCESS") or "").strip().lower()
    for row in rows.values():
        row["kind"] = "folder" if _is_folder(row["place"]) else "branch"
        if access in ("read", "none"):
            # Changes are off: show what is in force, so saving can't widen it.
            row["level"], row["create"] = "view", False
    elsewhere = "none" if reads else "read"
    return list(rows.values()), elsewhere


def place_changes(
    rows: list[dict], elsewhere: str, custom: bool, current_access: str = ""
) -> dict[str, Optional[str]]:
    """The settings for the page's places. ``custom``: no profile, so access
    itself is set here; under a profile the places only narrow it."""
    clean: dict[str, tuple[str, bool]] = {}
    for row in rows:
        place = str(row.get("place", "")).strip().strip("/")
        level = row.get("level")
        if not place:
            continue
        _check_place(place)
        if level not in LEVELS:
            raise PolicyError(f"Choose a level for {place}")
        create = row.get("create")
        if create not in (True, False, "ask"):
            create = bool(create)
        clean[place] = (level, create)
    writes = {p: v for p, v in clean.items() if v[0] != "view" or v[1]}
    read_only = [p for p, v in clean.items() if p not in writes]
    write_branches, write_paths, read_branches, read_paths = [], [], [], []
    for place, (level, create) in sorted(writes.items()):
        entry = format_place(place, level, create)
        (write_paths if _is_folder(place) else write_branches).append(entry)
    if elsewhere == "none":
        if not clean:
            raise PolicyError(
                "Add at least one place, or let Claude read everything else"
            )
        for place in sorted(clean):
            (read_paths if _is_folder(place) else read_branches).append(place)
    elif writes:
        # Read-only places inside places for changes: changes stop there.
        for place in sorted(read_only):
            entry = format_place(place, "view", False)
            (write_paths if _is_folder(place) else write_branches).append(entry)

    def joined(items):
        return ",".join(sorted(items)) or None

    changes: dict[str, Optional[str]] = {
        "HERETTO_WRITE_BRANCHES": joined(write_branches),
        "HERETTO_WRITE_PATHS": joined(write_paths),
        "HERETTO_READ_BRANCHES": joined(read_branches),
        "HERETTO_READ_PATHS": joined(read_paths),
    }
    if custom:
        if writes:
            changes["HERETTO_ACCESS"] = "write"
        elif current_access.strip().lower() == "none":
            changes["HERETTO_ACCESS"] = "none"  # kept: nothing changed it
        else:
            changes["HERETTO_ACCESS"] = None
    else:
        changes["HERETTO_ACCESS"] = None
    _check_round_trip(changes, writes, clean if elsewhere == "none" else {})
    return changes


def _check_round_trip(changes: dict, writes: dict, reads: dict) -> None:
    """The settings must read back as exactly the places given."""
    from .policy import write_targets

    found: dict[str, tuple[str, bool]] = {}
    for kind, key in (
        ("path", "HERETTO_WRITE_PATHS"),
        ("branch", "HERETTO_WRITE_BRANCHES"),
    ):
        paths = _names(changes.get(key)) if kind == "path" else []
        branches = _names(changes.get(key)) if kind == "branch" else []
        for target in write_targets(paths, branches):
            found[target[kind]] = (target["level"], target["create"])
    expected = dict(writes)
    if not reads:
        # Read-only places written as place:view inside places for changes.
        for place, value in found.items():
            if place not in expected and value == ("view", False):
                expected[place] = value
    read_back = set(_names(changes.get("HERETTO_READ_BRANCHES"))) | set(
        _names(changes.get("HERETTO_READ_PATHS"))
    )
    if found != expected or read_back != set(reads):
        raise PolicyError(
            "These places can't be written as settings exactly; nothing was saved"
        )


def option_changes(
    options: dict, current: Optional[dict[str, str]] = None
) -> dict[str, Optional[str]]:
    def text(name) -> Optional[str]:
        value = options.get(name)
        return value.strip() if isinstance(value, str) and value.strip() else None

    def listed(name) -> list[str]:
        value = options.get(name) or []
        if isinstance(value, str):
            value = _names(value)
        return [str(v).strip() for v in value if str(v).strip()]

    # Status rules: read is the protection Heretto CCMS has always had
    # (HERETTO_PROTECT_STATUS); the others are HERETTO_STATUS_RULES.
    rules = options.get("status_rules") or {}
    if not isinstance(rules, dict):
        rules = {}
    rules = {
        str(k).strip(): str(v).strip().lower()
        for k, v in rules.items()
        if str(k).strip()
    }
    for status, rule in rules.items():
        if rule not in STATUS_RULES:
            raise PolicyError(f"Choose what Claude may do in status {status}")
    for status in [*rules, *listed("own_statuses"), *listed("allowed_statuses"),
                   *listed("ask_statuses"), *listed("protect_status")]:
        if "," in status or ":" in status:
            raise PolicyError(
                f"The status name {status!r} has a comma or a colon, which a "
                "settings file can't hold; ask your Heretto administrator"
            )
    protected = sorted(
        {s for s, r in rules.items() if r == "read"} | set(listed("protect_status"))
    )
    status_rules = ",".join(
        f"{s}:{r}" for s, r in sorted(rules.items()) if r not in ("edit", "read")
    )
    # Asks: only what differs from the defaults is written.
    actions = options.get("actions") or {}
    if not isinstance(actions, dict):
        actions = {}
    mode = options.get("suggest_only")
    suggest_only = mode in (True, "on", "ask")
    actions = {**actions, "suggest_only_edits": "ask" if mode == "ask" else "deny"}
    asks = []
    for name, rule in sorted(actions.items()):
        if name not in ACTIONS or rule not in RULES:
            raise PolicyError(f"Choose allow, ask or deny for {name}")
        if rule != DEFAULT_ACTIONS[name]:
            asks.append(f"{name}:{rule}")
    # Tools the page doesn't show stay as they are; a feature's tools change
    # only when its box changes: ticked turns them all on; unticked turns them
    # off if they were all on (shown ticked), and leaves a partial set alone.
    tools = set(_names((current or {}).get("HERETTO_ENABLE_TOOLS")))
    features = set(listed("beta_features"))
    for feature in BETA_FEATURES:
        feature_tools = set(feature["tools"])
        if feature["id"] in features:
            tools |= feature_tools
        elif feature_tools <= tools:
            tools -= feature_tools
    publishing = "publishing" in features or bool(
        {"publish", "list_publishing_scenarios"} & tools
    )
    return {
        "HERETTO_AGENT_ID": text("agent_id"),
        "HERETTO_SUGGEST_ONLY": "true" if suggest_only else None,
        "HERETTO_OWN_STATUSES": ",".join(listed("own_statuses")) or None,
        "HERETTO_ALLOWED_STATUSES": ",".join(listed("allowed_statuses")) or None,
        "HERETTO_PROTECT_STATUS": ",".join(protected) or None,
        "HERETTO_ASK": ",".join(asks) or None,
        "HERETTO_STATUS_RULES": status_rules or None,
        "HERETTO_ASK_STATUSES": ",".join(listed("ask_statuses")) or None,
        "HERETTO_STYLE_GUIDE": text("style_guide"),
        "HERETTO_UPLOAD_DIRS": text("upload_dirs"),
        "HERETTO_ENABLE_TOOLS": ",".join(sorted(tools)) or None,
        "HERETTO_PUBLISH_SCENARIOS": text("publish_scenarios") if publishing else None,
    }


def form_changes(form: dict, current: dict[str, str]) -> dict[str, Optional[str]]:
    """Every managed setting from the page's form (None: remove it)."""
    connection = form.get("connection") or {}

    def given(name):
        value = connection.get(name)
        return value.strip() if isinstance(value, str) and value.strip() else None

    profile = (form.get("profile") or "").strip() or None
    changes: dict[str, Optional[str]] = {
        "HERETTO_ORG": given("org"),
        "HERETTO_BASE_URL": given("base_url"),
        "HERETTO_USER": given("user"),
        "HERETTO_AGENT_ACCOUNT": given("agent_account"),
        "HERETTO_PROFILE": profile,
    }
    if current.get("HERETTO_POLICY_FILE"):
        pass  # places come from the policy file; the page leaves them alone
    else:
        changes.update(
            place_changes(
                form.get("places") or [],
                form.get("elsewhere") or "read",
                custom=profile is None,
                current_access=current.get("HERETTO_ACCESS", ""),
            )
        )
    changes.update(option_changes(form.get("options") or {}, current))
    # What the environment sets wins over the file: don't write it there.
    for name in _environment():
        changes.pop(name, None)
    return changes


# Checking settings with the server's own code


@dataclass
class Problem:
    message: str
    field: Optional[str] = None  # the HERETTO_* setting it's about, if known

    def as_json(self) -> dict:
        return {"message": self.message, "field": self.field}


# What each setting is called on this page, for messages written for people.
PAGE_LABELS = {
    "HERETTO_ORG": "Organization",
    "HERETTO_BASE_URL": "Heretto address",
    "HERETTO_USER": "Your Heretto username",
    "HERETTO_AGENT_ACCOUNT": "Agent account (optional)",
    "HERETTO_API_TOKEN": "API token",
    "HERETTO_PROFILE": "Setup",
    "HERETTO_ACCESS": "Where Claude works",
    "HERETTO_WRITE_BRANCHES": "Where Claude works",
    "HERETTO_WRITE_PATHS": "Where Claude works",
    "HERETTO_READ_BRANCHES": "Everything else",
    "HERETTO_READ_PATHS": "Everything else",
    "HERETTO_AGENT_ID": "Name recorded on changes",
    "HERETTO_SUGGEST_ONLY": "Suggestions only",
    "HERETTO_OWN_STATUSES": "Claude's own (Statuses)",
    "HERETTO_ALLOWED_STATUSES": "Claude may set it (Statuses)",
    "HERETTO_ASK": "When Claude asks",
    "HERETTO_STATUS_RULES": "Statuses",
    "HERETTO_ASK_STATUSES": "Statuses",
    "HERETTO_PROTECT_STATUS": "Read only (Statuses)",
    "HERETTO_STYLE_GUIDE": "Style guide",
    "HERETTO_UPLOAD_DIRS": "Images folder",
    "HERETTO_ENABLE_TOOLS": "Beta features",
    "HERETTO_PUBLISH_SCENARIOS": "Publishing scenarios that Claude may run",
}
_NARROW_ONLY = "; your settings can only narrow a profile, never widen it"
# A setting that goes beyond the setup: what it asks for, in the page's words.
_BEYOND = [
    (
        re.compile(r"HERETTO_ACCESS=\S+ would go beyond the profile's access \(read\)"),
        lambda m: "it is read only, so no place can allow changes",
    ),
    (
        re.compile(r"HERETTO_SUGGEST_ONLY=false would turn off suggestions-only mode"),
        lambda m: "it needs “Suggestions only” on",
    ),
    (
        re.compile(
            r"HERETTO_(?:ENABLE_TOOLS (?:adds|turns on)) ([^,;]+(?:, [^,;]+)*?)(?:, which the profile doesn't)?$"
        ),
        lambda m: (
            "it doesn't include the beta feature "
            + ", ".join(_feature_names(m[1].split(", ")))
        ),
    ),
    (
        re.compile(r"HERETTO_PUBLISH_SCENARIOS adds (.+)"),
        lambda m: f"it doesn't allow the publishing scenarios {m[1]}",
    ),
    (
        re.compile(r"HERETTO_UPLOAD_DIRS adds (.+)"),
        lambda m: f"it doesn't allow the images folder {m[1]}",
    ),
    (
        re.compile(r"HERETTO_OWN_STATUSES adds (.+)"),
        lambda m: f"it doesn't count status {m[1]} as Claude's own",
    ),
    (
        re.compile(r"HERETTO_ALLOWED_STATUSES adds (.+)"),
        lambda m: f"it doesn't let Claude set status {m[1]}",
    ),
    (
        re.compile(r"HERETTO_ASK sets (\w+) to (\w+), beyond (\w+)"),
        lambda m: f"for “{ACTIONS[m[1]][0]}” it allows at most "
        f"{_RULE_WORDS[m[3]]}, not {_RULE_WORDS[m[2]]}",
    ),
    (
        re.compile(r"HERETTO_STATUS_RULES sets (.+) to (\w+), beyond (\w+)"),
        lambda m: f"in status {m[1]} it allows at most "
        f"{_STATUS_RULE_WORDS[m[3]]}, not {_STATUS_RULE_WORDS[m[2]]}",
    ),
    (
        re.compile(r"HERETTO_(?:WRITE|READ)_(?:PATHS|BRANCHES) allows (.+) in (.+)"),
        lambda m: f"it doesn't allow {_level_words(m[1])} in {m[2]}",
    ),
]


_RULE_WORDS = {"allow": "Allow", "ask": "Ask first", "deny": "Deny"}
_STATUS_RULE_WORDS = {
    "edit": "edits",
    "ask": "edits after asking",
    "suggest": "suggestions",
    "comment": "comments",
    "read": "reading",
}


def _feature_names(tools: list[str]) -> list[str]:
    names = []
    for tool in tools:
        feature = next((f for f in BETA_FEATURES if tool.strip() in f["tools"]), None)
        name = feature["label"] if feature else tool.strip()
        if name not in names:
            names.append(name)
    return names


def _level_words(action: str) -> str:
    level = re.fullmatch(r"(\w+) on other people's content", action)
    if level:
        return f"the level {level[1].capitalize()} for other people's content"
    return {
        "changes": "changes",
        "reading": "reading",
        "creating content": "creating content",
    }.get(action, action)


def friendly(message: str) -> str:
    """A settings problem in the page's words: setups, not profiles, and the
    page's labels, not HERETTO_* names."""
    setup = re.match(
        r"Profile '([^']+)': (.+)" + re.escape(_NARROW_ONLY) + "$", message
    )
    place = re.match(
        r"(.+), but profile '([^']+)' doesn't"
        + re.escape(":" + _NARROW_ONLY[1:])
        + "$",
        message,
    )
    if setup or place:
        name, what = (setup[1], setup[2]) if setup else (place[2], place[1])
        for pattern, words in _BEYOND:
            found = pattern.fullmatch(what)
            if found:
                what = words(found)
                break
        else:
            what = _labelled(what)
        return (
            f"The “{name}” setup doesn't allow this: {what}. The setup sets the "
            "most Claude can do, and the choices on this page can only narrow "
            "it. Undo this choice, or choose a setup that allows it."
        )
    needs = re.fullmatch(
        r"Profile '([^']+)' needs HERETTO_(WRITE_PATHS|WRITE_BRANCHES).*", message
    )
    if needs:
        thing = "a folder" if needs[2] == "WRITE_PATHS" else "a branch"
        return (
            f"The “{needs[1]}” setup needs {thing} to work in: add one under "
            "“Where Claude works”."
        )
    message = re.sub(r"\bProfile '([^']+)'", r"The “\1” setup", message)
    message = re.sub(r"\bprofile '([^']+)'", r"the “\1” setup", message)
    return _labelled(message)


def _labelled(text: str) -> str:
    for name in sorted(PAGE_LABELS, key=len, reverse=True):
        text = re.sub(rf"{name}(=\S+)?", f"“{PAGE_LABELS[name]}”", text)
    return text


def _problem(message: str) -> Problem:
    return Problem(friendly(message), _field_of(message))


def _field_of(message: str) -> Optional[str]:
    # The longest name first: shorter names can be substrings of longer ones.
    names = (*MANAGED_KEYS, "HERETTO_POLICY_FILE", "HERETTO_DISABLE_TOOLS")
    for name in sorted(names, key=len, reverse=True):
        if name in message:
            return name
    return None


def candidate_settings(values: dict[str, str]) -> Settings:
    """Settings as the server would load them from ``values`` (the file's,
    with the environment's on top), without the keychain."""
    kwargs: dict[str, Any] = {}
    for name, value in values.items():
        key = name.lower()
        if key in Settings.model_fields:
            kwargs[key] = value
        elif name.startswith("HERETTO_") and name != "HERETTO_ENV_FILE":
            raise ConfigError(f"Unknown setting {name}")
    kwargs.setdefault("heretto_api_token", SecretStr("not-checked"))
    settings = Settings(_env_file=None, **kwargs)
    if settings.heretto_profile is not None:
        settings = config_module.apply_profile(settings)
    return settings


async def check_settings(
    values: dict[str, str],
    resolve_folder: Optional[Callable[[str], Awaitable[str]]] = None,
) -> list[Problem]:
    """What would stop the server starting with ``values``; [] if nothing."""
    from .profile import check_narrows

    try:
        settings = candidate_settings(values)
        from .server import check_tool_switches

        check_tool_switches(settings)
        config = config_module.policy_config(settings)
        narrowing = config_module.narrowing_config(settings)
        if config.access == "write":
            from .server import AGENT_ID

            agent = settings.heretto_agent_id
            if not agent or not AGENT_ID.fullmatch(agent):
                return [
                    Problem(
                        "Writing needs a name recorded on changes: letters, "
                        "digits and . _ @ -, starting with a letter or digit, up "
                        "to 64 characters",
                        "HERETTO_AGENT_ID",
                    )
                ]
            from .server import _check_user_identity

            _check_user_identity(settings)

        async def no_folders(uuid: str) -> str:
            raise PolicyError(
                f"Folder {uuid} in the policy is checked when the server starts"
            )

        resolve = resolve_folder or no_folders
        policy = await build_policy(config, settings.heretto_org, resolve)
        if narrowing is not None:
            own = await build_policy(narrowing, settings.heretto_org, resolve)
            check_narrows(policy, settings, settings.heretto_org)
            intersect(policy, own)
    except ValidationError as e:
        return [
            Problem(
                friendly(err["msg"].removeprefix("Value error, ")),
                str(err["loc"][0]).upper() if err["loc"] else None,
            )
            for err in e.errors()
        ]
    except (ConfigError, PolicyError, ValueError) as e:
        return [_problem(str(e))]
    return []


# Heretto, read only


@dataclass(frozen=True)
class Connection:
    org: str
    base_url: Optional[str]
    account: str
    token: Optional[str]  # None: the keychain's

    @property
    def address(self) -> str:
        return (self.base_url or f"https://{self.org}.heretto.com").rstrip("/")


ClientFactory = Callable[[Connection], Awaitable[tuple[HerettoCCMSClient, bool]]]


async def default_client_factory(conn: Connection) -> tuple[HerettoCCMSClient, bool]:
    """A read-only client for ``conn``; the caller closes it (True)."""
    token = conn.token
    if not token:
        from .keychain import load_token

        token = load_token(conn.address, conn.account)
    if not token:
        raise ConfigError("Enter the API token, or store it first")
    settings = Settings(
        _env_file=None,
        heretto_org=conn.org,
        heretto_base_url=conn.base_url,
        heretto_user=conn.account,
        heretto_api_token=SecretStr(token),
    )
    return HerettoCCMSClient(settings, policy=Policy(access=Access.READ)), True


class Heretto:
    """Read-only calls to Heretto for the page, stopping after a refused
    sign-in (5 refusals lock the account for 30 minutes)."""

    def __init__(self, factory: ClientFactory):
        self.factory = factory
        self._refused: set[str] = set()

    @staticmethod
    def _key(conn: Connection, client: HerettoCCMSClient) -> str:
        """The address, account and the token actually used (hashed)."""
        settings = getattr(client, "settings", None)
        token = settings.api_token if settings is not None else conn.token or ""
        digest = hashlib.sha256(token.encode()).hexdigest()
        return f"{conn.address}|{conn.account.casefold()}|{digest}"

    async def call(self, conn: Connection, use: Callable[[HerettoCCMSClient], Any]):
        client, close = await self.factory(conn)
        key = self._key(conn, client)
        if key in self._refused:
            if close:
                await client.aclose()
            raise CredentialsRefused(REFUSED_MESSAGE)
        try:
            return await use(client)
        except CredentialsRefused:
            self._refused.add(key)
            raise CredentialsRefused(REFUSED_MESSAGE) from None
        finally:
            if close:
                await client.aclose()


# Apps to connect


def _executable() -> str:
    """This install's own command: the one beside the running Python, before
    whatever comes first on PATH (which may be another install)."""
    beside = Path(sys.executable).parent / (
        "heretto-ccms-mcp.exe" if os.name == "nt" else "heretto-ccms-mcp"
    )
    if beside.is_file():
        return str(beside)
    return shutil.which("heretto-ccms-mcp") or str(beside)


def configure_command() -> str:
    """The terminal command that opens the settings page for the server
    running now: this install's program, and the settings file it reads."""
    parts = [_executable(), "configure"]
    named = os.environ.get(config_module.ENV_FILE_VARIABLE, "").strip()
    if named:
        parts += ["--env-file", named]
    if os.name == "nt":
        return subprocess.list2cmdline(parts)
    import shlex

    return shlex.join(parts)


def desktop_config_path() -> Path:
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library/Application Support/Claude/claude_desktop_config.json"
        )
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", "")) / "Claude/claude_desktop_config.json"
    return Path.home() / ".config/Claude/claude_desktop_config.json"


def _app_support(*parts: str) -> Path:
    """A folder in the platform's per-user application data."""
    if sys.platform == "darwin":
        return Path.home().joinpath("Library/Application Support", *parts)
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", "")).joinpath(*parts)
    return Path.home().joinpath(".config", *parts)


# Apps whose MCP servers are listed in a JSON file the page can edit (after a
# backup): where the file is, the key that holds the servers, how an entry
# looks, and what to do afterwards.
JSON_APPS = (
    {
        "id": "cursor",
        "name": "Cursor",
        "path": lambda: Path.home() / ".cursor/mcp.json",
        "key": "mcpServers",
        "stdio_type": False,
        "after": "Restart Cursor, then check that heretto-ccms is on in Cursor "
        "Settings, MCP.",
    },
    {
        "id": "vscode",
        "name": "VS Code",
        "path": lambda: _app_support("Code", "User") / "mcp.json",
        "key": "servers",
        "stdio_type": True,
        "after": "In VS Code, open the Extensions view's MCP servers list, or run "
        "MCP: List Servers, and start heretto-ccms. Use it in Copilot Chat's agent "
        "mode.",
    },
    {
        "id": "windsurf",
        "name": "Windsurf",
        "path": lambda: Path.home() / ".codeium/windsurf/mcp_config.json",
        "key": "mcpServers",
        "stdio_type": False,
        "after": "In Windsurf, press refresh in Cascade's MCP servers panel.",
    },
    {
        "id": "gemini",
        "name": "Gemini CLI",
        "path": lambda: Path.home() / ".gemini/settings.json",
        "key": "mcpServers",
        "stdio_type": False,
        "after": "Start a new Gemini CLI session; /mcp lists heretto-ccms.",
    },
)


def _server_entry(env_file: Path, stdio_type: bool = False) -> dict:
    entry = {"command": _executable(), "env": {"HERETTO_ENV_FILE": str(env_file)}}
    return {"type": "stdio", **entry} if stdio_type else entry


def _json_has_server(path: Path, key: str = "mcpServers") -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and SERVER_NAME in (data.get(key) or {})


def _codex_has_server() -> bool:
    try:
        data = tomllib.loads(
            (Path.home() / ".codex/config.toml").read_text(encoding="utf-8")
        )
    except (OSError, tomllib.TOMLDecodeError):
        return False
    return SERVER_NAME in (data.get("mcp_servers") or {})


def detect_clients(env_file: Path) -> list[dict]:
    exe = _executable()
    # Commands run the program found here, not a name looked up again later.
    claude = shutil.which("claude")
    codex = shutil.which("codex")
    desktop = desktop_config_path()
    via_extension = config_module.desktop_access is not None
    snippet_json = json.dumps(
        {
            "mcpServers": {
                SERVER_NAME: {
                    "command": exe,
                    "env": {"HERETTO_ENV_FILE": str(env_file)},
                }
            }
        },
        indent=2,
    )
    apps = [
        {
            "id": "claude-desktop",
            "name": "Claude Desktop",
            "connected": via_extension or _json_has_server(desktop),
            "via_extension": via_extension,
            "can_connect": not via_extension and desktop.parent.is_dir(),
            "file": str(desktop),
            "snippet": snippet_json,
        },
        {
            "id": "claude-code",
            "name": "Claude Code",
            "connected": _json_has_server(Path.home() / ".claude.json"),
            "can_connect": claude is not None,
            "command": [
                claude or "claude",
                "mcp",
                "add",
                "--scope",
                "user",
                SERVER_NAME,
                "-e",
                f"HERETTO_ENV_FILE={env_file}",
                "--",
                exe,
            ],
        },
        {
            "id": "codex",
            "name": "Codex",
            "connected": _codex_has_server(),
            "can_connect": codex is not None,
            "command": [
                codex or "codex",
                "mcp",
                "add",
                SERVER_NAME,
                "--env",
                f"HERETTO_ENV_FILE={env_file}",
                "--",
                exe,
            ],
        },
    ]
    for app in JSON_APPS:
        path = app["path"]()
        apps.append(
            {
                "id": app["id"],
                "name": app["name"],
                "connected": _json_has_server(path, app["key"]),
                # The app keeps its settings there once it has run.
                "can_connect": path.parent.is_dir(),
                "file": str(path),
                "snippet": json.dumps(
                    {
                        app["key"]: {
                            SERVER_NAME: _server_entry(env_file, app["stdio_type"])
                        }
                    },
                    indent=2,
                ),
            }
        )
    return apps


def _backup(path: Path) -> Path:
    """A copy of ``path`` beside it, with the same mode, under a new name."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup = path.with_name(f"{path.name}.{stamp}.bak")
    mode = stat.S_IMODE(path.stat().st_mode)
    fd = os.open(
        backup,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        mode,
    )
    with os.fdopen(fd, "wb") as out:
        out.write(path.read_bytes())
    return backup


def _drop_older_backups(path: Path, keep: Path) -> None:
    """Remove this page's backups of ``path`` between the first and ``keep``
    (its own names only, regular files only): each can hold another app's
    secrets, so copies don't pile up. The first stays, as the app's file
    before Heretto CCMS was ever added, and so does the newest. A file that
    can't be removed is left: the connection itself succeeded."""
    ours = re.compile(re.escape(path.name) + r"\.[0-9]{8}-[0-9]{6}-[0-9]{6}\.bak")
    try:
        backups = sorted(
            f
            for f in path.parent.iterdir()
            if ours.fullmatch(f.name) and not f.is_symlink() and f.is_file()
        )
        for old in backups[1:]:
            if old != keep:
                with contextlib.suppress(OSError):
                    old.unlink()
    except OSError:
        pass


def _write_keeping_mode(path: Path, text: str) -> None:
    """Replace ``path`` atomically through a new private file, keeping the
    original's mode (other apps' configs can hold their API keys)."""
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(
        tmp,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
        mode,
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.chmod(tmp, mode)  # not narrowed by the umask
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def connect_desktop(env_file: Path, path: Optional[Path] = None) -> dict:
    """Add this server to Claude Desktop's config (see connect_json)."""
    return connect_json(
        path or desktop_config_path(),
        "mcpServers",
        _server_entry(env_file),
        "Quit Claude Desktop completely and open it again.",
    )


def connect_app(app_id: str, env_file: Path) -> dict:
    """Add this server to one of JSON_APPS (see connect_json)."""
    app = next((a for a in JSON_APPS if a["id"] == app_id), None)
    if app is None:
        raise ValueError(f"Unknown app {app_id!r}")
    path = app["path"]()
    if not path.parent.is_dir():
        raise ValueError(f"{app['name']} isn't installed on this computer")
    return connect_json(
        path, app["key"], _server_entry(env_file, app["stdio_type"]), app["after"]
    )


def connect_json(path: Path, key: str, entry: dict, after: str) -> dict:
    """Add this server under ``key`` in an app's JSON config, after a backup.
    Other entries and settings are kept as they are. A file that isn't plain
    JSON (for example, one with comments) is left alone. A config that is a
    symlink is followed, and its target is written."""
    if path.is_symlink():
        path = path.resolve()
    data: dict = {}
    backup = None
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except ValueError:
            raise ValueError(
                f"{path} isn't plain JSON (it may have comments), so it wasn't "
                "changed. Add the snippet by hand, or fix it and connect again."
            ) from None
        if not isinstance(data, dict):
            raise ValueError(f"{path} isn't a JSON object, so it wasn't changed")
        backup = _backup(path)
    servers = data.setdefault(key, {})
    if not isinstance(servers, dict):
        raise ValueError(f"{key} in {path} isn't an object; it wasn't changed")
    servers[SERVER_NAME] = entry
    _write_keeping_mode(path, json.dumps(data, indent=2) + "\n")
    if backup:
        _drop_older_backups(path, backup)
    return {
        "ok": True,
        "message": f"Added to {path}. {after}",
        "backup": str(backup) if backup else None,
    }


def run_command(command: list[str]) -> dict:
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "message": f"{command[0]} didn't run: {e}"}
    output = (done.stdout + done.stderr).strip()
    return {"ok": done.returncode == 0, "message": output[-2000:]}


# The page's state


# The built-in setups, as the page describes them to people.
SETUP_BLURBS = {
    "researcher": "Reads and searches everything. Changes nothing.",
    "reviewer": "Proposes every change as a suggestion or comment for a person "
    "to accept.",
    "sandbox": "Edits directly, but only in the folders you choose below.",
    "branch": "Edits directly in the branch you choose below.",
    "maintainer": "Edits anywhere the account can. Can also publish and start "
    "translation jobs.",
}


def _setup_ceilings(profile) -> dict:
    """The most a setup allows for each ask and status: the page offers
    nothing beyond them (the settings can only narrow a setup)."""
    config = profile.policy_config()
    return {
        "max_actions": {**DEFAULT_ACTIONS, **config.actions},
        "max_status_rules": dict(config.status_rules),
    }


def _setup_limits(profile) -> list[str]:
    """What a setup limits, in the page's words: the choices on the page can
    only narrow these."""
    config = profile.policy_config()
    limits = []
    if config.access != "write":
        limits.append("Claude only reads: no place can allow changes.")
    else:
        if config.suggest_only:
            limits.append(
                "Every change is a suggestion or a comment, also in Claude's own "
                "documents, and Claude creates no new content."
            )
        if "write_paths" in profile.needs:
            limits.append("Claude changes content only in the folders you add.")
        if "write_branches" in profile.needs:
            limits.append("Claude changes content only on the branch you add.")
    protected = [
        v
        for k, values in config.protect.items()
        if k.casefold() == "status"
        for v in values
    ]
    if protected:
        limits.append(
            f"Claude never changes documents with status {', '.join(protected)}."
        )
    if not profile.tools("enable_tools"):
        limits.append("No beta features.")
    return limits


def _profiles() -> list[dict]:
    from .profile import BUILT_IN, read_profile

    result = []
    for name in ("researcher", "reviewer", "sandbox", "branch", "maintainer"):
        path = BUILT_IN / f"{name}.toml"
        if not path.is_file():
            continue
        profile = read_profile(path, source=name)
        result.append(
            {
                "id": name,
                "name": profile.name,
                "description": SETUP_BLURBS.get(name, profile.description),
                "needs": list(profile.needs),
                "beta": sorted(profile.tools("enable_tools")),
                "limits": _setup_limits(profile),
                **_setup_ceilings(profile),
            }
        )
    # The person's or the team's own profiles, as find_profile finds them by
    # name: a file in <state dir>/profiles/.
    state = os.environ.get("HERETTO_STATE_DIR") or "~/.heretto-ccms-mcp"
    folder = Path(state).expanduser() / "profiles"
    for path in sorted(folder.glob("*.toml")) if folder.is_dir() else []:
        if path.stem in {r["id"] for r in result}:
            continue
        try:
            profile = read_profile(path, source=path.name)
            limits = _setup_limits(profile)
        except Exception:  # an invalid file: the server would refuse it too
            continue
        result.append(
            {
                "id": path.stem,
                "name": profile.name,
                "description": profile.description or "Your own setup.",
                "needs": list(profile.needs),
                "beta": sorted(profile.tools("enable_tools")),
                "limits": limits,
                **_setup_ceilings(profile),
                "own": True,
            }
        )
    return result


def _shown(path: Path) -> str:
    """A path for people: the home folder as ~."""
    home = str(Path.home())
    text = str(path)
    return "~" + text[len(home) :] if text.startswith(home + os.sep) else text


def page_state(env_file: Path) -> dict:
    file_values = envfile.read(env_file)
    environment = _environment()
    values = {**file_values, **environment}
    rows, elsewhere = places_from(values)
    try:
        actions = {
            **DEFAULT_ACTIONS,
            **parse_rules(values.get("HERETTO_ASK"), ACTIONS, "HERETTO_ASK"),
        }
    except ValueError:
        actions = dict(DEFAULT_ACTIONS)  # shown as the defaults; saving fixes it
    status_rules: dict[str, str] = {}
    for item in _names(values.get("HERETTO_STATUS_RULES")):
        status, _, rule = item.rpartition(":")
        if status.strip() and rule.strip().lower() in STATUS_RULES:
            status_rules[status.strip()] = rule.strip().lower()
    for status in _names(values.get("HERETTO_PROTECT_STATUS")):
        status_rules[status] = "read"
    enabled = set(_names(values.get("HERETTO_ENABLE_TOOLS")))
    features = [
        f["id"] for f in BETA_FEATURES if set(f["tools"]) <= enabled
    ]  # ticked only when all of its tools are on
    org = values.get("HERETTO_ORG", "")
    user = values.get("HERETTO_USER", "")
    agent_account = values.get("HERETTO_AGENT_ACCOUNT", "")
    auth_account = agent_account or user
    token_stored = False
    if org and auth_account:
        conn = Connection(org, values.get("HERETTO_BASE_URL"), auth_account, None)
        with contextlib.suppress(Exception):
            from .keychain import load_token

            token_stored = bool(load_token(conn.address, auth_account))
    token_in_file = bool(file_values.get("HERETTO_API_TOKEN"))
    return {
        "env_file": _shown(env_file),
        "env_file_exists": env_file.exists(),
        "fixed": sorted(environment),
        "policy_file": values.get("HERETTO_POLICY_FILE"),
        "connection": {
            "org": org,
            "base_url": values.get("HERETTO_BASE_URL", ""),
            "user": user,
            "agent_account": agent_account,
            "token_stored": token_stored
            or token_in_file
            or bool(os.environ.get("HERETTO_API_TOKEN")),
            "token_in_file": token_in_file,
        },
        "profile": values.get("HERETTO_PROFILE", ""),
        "profile_fixed": "HERETTO_PROFILE" in environment,
        "profiles": _profiles(),
        "places": rows,
        "elsewhere": elsewhere,
        "options": {
            "agent_id": values.get("HERETTO_AGENT_ID", ""),
            "suggest_only": (
                ("ask" if actions.get("suggest_only_edits") == "ask" else "on")
                if _truthy(values.get("HERETTO_SUGGEST_ONLY"))
                else "off"
            ),
            "actions": {
                k: v for k, v in actions.items() if k != "suggest_only_edits"
            },
            "status_rules": status_rules,
            "ask_statuses": _names(values.get("HERETTO_ASK_STATUSES")),
            "own_statuses": _names(values.get("HERETTO_OWN_STATUSES")),
            "allowed_statuses": _names(values.get("HERETTO_ALLOWED_STATUSES")),
            "protect_status": _names(values.get("HERETTO_PROTECT_STATUS")),
            "style_guide": values.get("HERETTO_STYLE_GUIDE", ""),
            "upload_dirs": values.get("HERETTO_UPLOAD_DIRS", ""),
            "beta_features": features,
            "publish_scenarios": values.get("HERETTO_PUBLISH_SCENARIOS", ""),
        },
        "beta_features": [
            {k: f[k] for k in ("id", "label", "help")} for f in BETA_FEATURES
        ],
        "levels": list(LEVELS),
        "asks": [
            {"id": name, "label": label, "default": default}
            for name, (label, default) in ACTIONS.items()
            if name != "suggest_only_edits"
        ],
        "clients": detect_clients(env_file),
    }


# The web app


@dataclass
class _Session:
    secret: Optional[str]  # the address's one-time secret, until used
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    last_used: float = field(default_factory=time.monotonic)
    done: asyncio.Event = field(default_factory=asyncio.Event)


def _security_headers(response: Response, nonce: str = "") -> Response:
    script = f"'nonce-{nonce}'" if nonce else "'none'"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'none'; script-src {script}; style-src {script}; "
        "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def _refuse(status: int, message: str) -> Response:
    return _security_headers(JSONResponse({"error": message}, status_code=status))


def build_app(
    port: int,
    secret: str,
    factory: ClientFactory = default_client_factory,
    env_file: Optional[Path] = None,
    on_saved: Optional[Callable[[], Any]] = None,
) -> Starlette:
    """The app, answering only at 127.0.0.1:<port> to a visit with ``secret``
    and then to its session."""
    session = _Session(secret)
    heretto = Heretto(factory)
    host = f"127.0.0.1:{port}"
    origin = f"http://{host}"

    def settings_file() -> Path:
        return env_file or env_file_path()

    def same(given: Optional[str], expected: Optional[str]) -> bool:
        # As bytes: compare_digest refuses non-ASCII text with a TypeError.
        if not given or not expected:
            return False
        return secrets.compare_digest(given.encode(), expected.encode())

    def trusted(request: Request, api: bool) -> Optional[Response]:
        if request.headers.get("host") != host:
            return _refuse(403, "Wrong host")
        sent_origin = request.headers.get("origin")
        if sent_origin is not None and sent_origin != origin:
            return _refuse(403, "Wrong origin")
        if api:
            if not same(request.headers.get(SESSION_HEADER), session.token):
                return _refuse(401, "This settings page has closed. Open it again.")
            # Only an authenticated call keeps the page open.
            session.last_used = time.monotonic()
        return None

    async def page(request: Request) -> Response:
        """The page itself holds no settings: it asks the API for them."""
        refused = trusted(request, api=False)
        if refused:
            return refused
        nonce = secrets.token_urlsafe(16)
        html = (
            resources.files(__package__)
            .joinpath("ui/settings.html")
            .read_text(encoding="utf-8")
            .replace("{{nonce}}", nonce)
        )
        return _security_headers(HTMLResponse(html), nonce)

    async def open_session(request: Request) -> Response:
        """Swap the address's one-time secret for the session token."""
        refused = trusted(request, api=False)
        if refused:
            return refused
        try:
            body = json.loads(await request.body() or b"{}")
        except ValueError:
            return _refuse(400, "Expected JSON")
        given = body.get("k") if isinstance(body, dict) else None
        if not isinstance(given, str) or not same(given, session.secret):
            return _refuse(
                401,
                "This link was already used or has closed. Open the settings "
                "again from Claude, or run heretto-ccms-mcp configure.",
            )
        session.secret = None  # one time only
        session.last_used = time.monotonic()
        return _security_headers(JSONResponse({"session": session.token}))

    def api(handler):
        async def endpoint(request: Request) -> Response:
            refused = trusted(request, api=True)
            if refused:
                return refused
            body: dict = {}
            if request.method == "POST":
                raw = await request.body()
                try:
                    body = json.loads(raw) if raw.strip() else {}
                except ValueError:
                    return _refuse(400, "Expected JSON")
                if not isinstance(body, dict):
                    return _refuse(400, "Expected a JSON object")
            try:
                result = await handler(request, body)
            except CredentialsRefused as e:
                return _refuse(409, str(e))
            except (ConfigError, PolicyError, ValueError) as e:
                return _refuse(422, str(e))
            except Exception as e:  # keep the page usable; say what went wrong
                logger.exception("Settings page request failed")
                return _refuse(502, f"Heretto didn't answer as expected: {e}")
            return _security_headers(JSONResponse(result))

        return endpoint

    def connection_of(body: dict) -> Connection:
        given = body.get("connection") or {}
        current = {**envfile.read(settings_file()), **_environment()}

        def value(key, name):
            raw = given.get(name)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
            return current.get(key) or None

        org = value("HERETTO_ORG", "org")
        user = value("HERETTO_USER", "user")
        agent_account = value("HERETTO_AGENT_ACCOUNT", "agent_account")
        auth_account = agent_account or user
        if not org or not auth_account:
            raise ConfigError("Enter the organization and your Heretto username first")
        token = given.get("token")
        return Connection(
            org,
            value("HERETTO_BASE_URL", "base_url"),
            auth_account,
            token.strip() if isinstance(token, str) and token.strip() else None,
        )

    async def state(request, body):
        return page_state(settings_file())

    async def test_connection(request, body):
        conn = connection_of(body)

        async def use(client):
            version = await client.check_version()
            branches = await client.get_branches()
            return {
                "ok": True,
                "version": version,
                "branches": len(branches),
                "message": f"Connected to Heretto {version} as {conn.account}. "
                f"It can see {len(branches)} branch"
                + ("" if len(branches) == 1 else "es")
                + ".",
            }

        return await heretto.call(conn, use)

    async def branches(request, body):
        conn = connection_of(body)

        async def use(client):
            raw = await client.get_branches()
            result = []
            for branch in raw:
                repos = branch.get("repository") or []
                repos = [repos] if isinstance(repos, dict) else repos
                result.append(
                    {
                        "name": branch.get("name"),
                        "repositories": [r["name"] for r in repos if r.get("name")],
                    }
                )
            return {"branches": [b for b in result if b["name"]]}

        return await heretto.call(conn, use)

    async def folders(request, body):
        conn = connection_of(body)
        within = str(body.get("within") or "").strip().strip("/")
        query = str(body.get("query") or "").strip()
        if not within or len(query) < 2:
            return {"folders": []}

        async def use(client):
            paths = await client.find_folders(Policy(), within, query, limit=25)
            return {"folders": paths}

        return await heretto.call(conn, use)

    async def statuses(request, body):
        conn = connection_of(body)

        async def use(client):
            # Asked afresh each time (no cache): the configuration can change
            # in Heretto at any time, and "Reload from Heretto" relies on it.
            config = await client.org_config(refresh=True)
            return {
                "statuses": [
                    {"name": s.name, "label": s.label, "editing": s.editing}
                    for s in config.statuses
                ],
                "content_types": sorted(
                    c.name for c in config.content_types if c.creatable
                ),
                "templates": [
                    {"label": t.label, "content_type": t.content_type}
                    for t in config.templates
                ],
                "note": config.unavailable,
            }

        return await heretto.call(conn, use)

    async def planned(body) -> tuple[dict, dict, list[Problem]]:
        path = settings_file()
        current = envfile.read(path)
        changes = form_changes(body.get("form") or {}, current)
        after = {k: v for k, v in current.items() if k not in changes}
        after.update({k: v for k, v in changes.items() if v is not None})
        problems = await check_settings({**after, **_environment()})
        return changes, after, problems

    async def validate(request, body):
        try:
            _, _, problems = await planned(body)
        except PolicyError as e:
            problems = [_problem(str(e))]
        return {"ok": not problems, "problems": [p.as_json() for p in problems]}

    async def save(request, body):
        try:
            changes, after, problems = await planned(body)
        except PolicyError as e:
            problems = [_problem(str(e))]
            changes, after = {}, {}
        if problems:
            return {"ok": False, "problems": [p.as_json() for p in problems]}
        # The file is checked (rendered and read back) before the token is
        # stored, so a file that can't be written doesn't leave a new token.
        envfile.render(settings_file(), changes, header=FILE_HEADER)
        token = ((body.get("form") or {}).get("connection") or {}).get("token")
        stored_in = None
        if isinstance(token, str) and token.strip():
            from .keychain import store_token

            # The environment's connection (a Desktop extension's form) wins.
            merged = {**after, **_environment()}
            auth = (
                merged.get("HERETTO_AGENT_ACCOUNT")
                or merged.get("HERETTO_USER", "")
            )
            if not merged.get("HERETTO_ORG") or not auth:
                raise ConfigError("Enter the organization and your Heretto username")
            conn = Connection(
                merged["HERETTO_ORG"],
                merged.get("HERETTO_BASE_URL"),
                auth,
                None,
            )
            stored_in = await asyncio.to_thread(
                store_token, conn.address, conn.account, token.strip()
            )
        envfile.update(settings_file(), changes, header=FILE_HEADER)
        applied = None
        if on_saved is not None:
            outcome = on_saved()
            if asyncio.iscoroutine(outcome):
                outcome = await outcome
            # What the running server did with the new settings, for people.
            applied = outcome if isinstance(outcome, str) else None
        return {
            "ok": True,
            "applied": applied,
            "file": _shown(settings_file()),
            "token_stored_in": stored_in,
            "state": page_state(settings_file()),
        }

    async def connect(request, body):
        which = request.path_params["client"]
        path = settings_file()
        if which == "claude-desktop":
            if config_module.desktop_access is not None:
                return {"ok": True, "message": "Connected through the extension."}
            return await asyncio.to_thread(connect_desktop, path)
        if any(a["id"] == which for a in JSON_APPS):
            return await asyncio.to_thread(connect_app, which, path)
        found = {c["id"]: c for c in detect_clients(path)}.get(which)
        if found is None or "command" not in found:
            raise ValueError(f"Unknown app {which!r}")
        if not found["can_connect"]:
            raise ValueError(f"{found['name']} isn't installed on this computer")
        return await asyncio.to_thread(run_command, found["command"])

    async def ping(request, body):
        return {"ok": True}

    async def done(request, body):
        session.done.set()
        return {"ok": True}

    routes = [
        Route("/", page, methods=["GET"]),
        Route("/api/session", open_session, methods=["POST"]),
        Route("/api/state", api(state), methods=["GET"]),
        Route("/api/test-connection", api(test_connection), methods=["POST"]),
        Route("/api/branches", api(branches), methods=["POST"]),
        Route("/api/folders", api(folders), methods=["POST"]),
        Route("/api/statuses", api(statuses), methods=["POST"]),
        Route("/api/validate", api(validate), methods=["POST"]),
        Route("/api/save", api(save), methods=["POST"]),
        Route("/api/connect/{client}", api(connect), methods=["POST"]),
        Route("/api/ping", api(ping), methods=["POST"]),
        Route("/api/done", api(done), methods=["POST"]),
    ]
    app = Starlette(routes=routes)
    app.state.session = session
    return app


# Running it


class _QuietServer:
    """uvicorn without its signal handlers and logging setup, so it can run
    inside the MCP server's event loop (whose stdout is the protocol)."""

    def __init__(self, app: Starlette, sock: socket.socket):
        import uvicorn

        class Server(uvicorn.Server):
            def capture_signals(self):
                return contextlib.nullcontext()

        self._server = Server(
            uvicorn.Config(
                app,
                log_config=None,
                access_log=False,
                lifespan="off",
                log_level="warning",
            )
        )
        self._sock = sock

    async def serve(self) -> None:
        await self._server.serve(sockets=[self._sock])

    def stop(self) -> None:
        self._server.should_exit = True

    @property
    def started(self) -> bool:
        return self._server.started


@dataclass
class SettingsApp:
    url: str
    _server: _QuietServer
    _task: asyncio.Task
    _watch: asyncio.Task
    session: _Session

    async def stop(self) -> None:
        self._server.stop()
        self._watch.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await asyncio.wait_for(self._task, 5)

    @property
    def closed(self) -> bool:
        return self._task.done()

    async def wait(self) -> None:
        """Until the page says Done, it's idle too long, or it's stopped."""
        await self._task


async def start(
    client_factory: ClientFactory = default_client_factory,
    env_file: Optional[Path] = None,
    on_saved: Optional[Callable[[], Any]] = None,
    idle_seconds: int = IDLE_SECONDS,
) -> SettingsApp:
    """Serve the settings page in the running event loop. Returns its one-time
    address; never give it to the model."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    sock.listen(16)
    sock.setblocking(False)
    port = sock.getsockname()[1]
    secret = secrets.token_urlsafe(32)
    app = build_app(port, secret, client_factory, env_file, on_saved)
    session: _Session = app.state.session
    server = _QuietServer(app, sock)
    task = asyncio.create_task(server.serve())

    async def watch():
        while True:
            await asyncio.sleep(min(30, idle_seconds))
            idle = time.monotonic() - session.last_used
            if session.done.is_set() or idle > idle_seconds:
                await asyncio.sleep(1)  # let the last answer go out
                server.stop()
                return

    watcher = asyncio.create_task(watch())
    for _ in range(100):
        if server.started or task.done():
            break
        await asyncio.sleep(0.02)
    if task.done():
        task.result()  # raises what stopped it
    return SettingsApp(
        f"http://127.0.0.1:{port}/#k={secret}", server, task, watcher, session
    )


def main(argv: list[str], out=print, open_browser=webbrowser.open) -> int:
    """``heretto-ccms-mcp configure [--env-file PATH]``: open the settings page
    and wait. --env-file names the settings file to edit, as HERETTO_ENV_FILE
    does for the server."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="heretto-ccms-mcp configure",
        description="Open the Heretto CCMS settings page in your browser.",
    )
    parser.add_argument(
        "--env-file",
        metavar="PATH",
        help=(
            "the settings file to edit: the one your client's server reads "
            f"(its {config_module.ENV_FILE_VARIABLE}). Default: "
            f"${config_module.ENV_FILE_VARIABLE}, or "
            f"{config_module.DEFAULT_ENV_FILE}"
        ),
    )
    parser.add_argument(
        "--print-url",
        action="store_true",
        help="print the page's one-time address even when output isn't a terminal",
    )
    args = parser.parse_args(argv)
    # The address signs in to the page: keep it out of logs and other
    # programs' output unless asked.
    show_url = args.print_url or sys.stdout.isatty()
    if args.env_file:
        os.environ[config_module.ENV_FILE_VARIABLE] = str(
            Path(args.env_file).expanduser().resolve()
        )

    async def run() -> int:
        app = await start()
        if show_url:
            out("Heretto CCMS settings are open in your browser.")
        else:
            out("Heretto CCMS settings: Opened in your browser.")
        out(f"Settings file: {_shown(env_file_path())}")
        if show_url:
            out("If the browser didn't open, paste this address into it:")
            out(f"  {app.url}")
        else:
            out(
                "If the browser didn't open, run this again in a terminal, or "
                "with --print-url, to see the page's address."
            )
        out(
            "The page works on this computer only. Close it with Done, or press "
            "Ctrl+C here."
        )
        with contextlib.suppress(Exception):
            open_browser(app.url)
        try:
            await app.wait()
        except (KeyboardInterrupt, asyncio.CancelledError):
            await app.stop()
        out("Settings closed.")
        return 0

    try:
        return asyncio.run(run())
    except KeyboardInterrupt:
        return 0
