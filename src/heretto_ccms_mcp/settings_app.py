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
minutes without use. Its address carries a one-time secret, which the first
visit swaps for a session cookie (HttpOnly, SameSite=Strict); every API call
needs that cookie and a custom header, and a Host of exactly 127.0.0.1:<port>
(so a web page can't reach it through DNS rebinding). Responses are never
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
import secrets
import shutil
import socket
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
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from . import config as config_module
from . import envfile
from .client import CredentialsRefused, HerettoCCMSClient
from .config import ConfigError, Settings
from .policy import (
    LEVELS,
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
COOKIE = "heretto_settings"
HEADER = "x-heretto-settings"
IDLE_SECONDS = 15 * 60
DEFAULT_OWN_STATUSES = ["draft"]

# The settings this page writes. Everything else in the file is kept as is.
CONNECTION_KEYS = ("HERETTO_ORG", "HERETTO_BASE_URL", "HERETTO_ACCOUNT")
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
    "HERETTO_PROTECT_STATUS",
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
    """The settings file the server reads: HERETTO_ENV_FILE, or the default."""
    named = os.environ.get(config_module.ENV_FILE_VARIABLE, "").strip()
    return Path(named or config_module.DEFAULT_ENV_FILE).expanduser()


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
    for row in rows.values():
        row["kind"] = "folder" if _is_folder(row["place"]) else "branch"
    elsewhere = "none" if reads else "read"
    return list(rows.values()), elsewhere


def place_changes(
    rows: list[dict], elsewhere: str, custom: bool
) -> dict[str, Optional[str]]:
    """The settings for the page's places. ``custom``: no profile, so access
    itself is set here; under a profile the places only narrow it."""
    clean: dict[str, tuple[str, bool]] = {}
    for row in rows:
        place = str(row.get("place", "")).strip().strip("/")
        level = row.get("level")
        if not place:
            continue
        if level not in LEVELS:
            raise PolicyError(f"Choose a level for {place}")
        clean[place] = (level, bool(row.get("create")))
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
        changes["HERETTO_ACCESS"] = "write" if writes else None
    else:
        changes["HERETTO_ACCESS"] = None
    return changes


def option_changes(options: dict) -> dict[str, Optional[str]]:
    def text(name) -> Optional[str]:
        value = options.get(name)
        return value.strip() if isinstance(value, str) and value.strip() else None

    def listed(name) -> list[str]:
        value = options.get(name) or []
        if isinstance(value, str):
            value = _names(value)
        return [str(v).strip() for v in value if str(v).strip()]

    own = listed("own_statuses")
    if not own:
        raise PolicyError(
            "Choose at least one status in which Claude's own documents stay its own"
        )
    tools: list[str] = []
    features = set(listed("beta_features"))
    for feature in BETA_FEATURES:
        if feature["id"] in features:
            tools.extend(feature["tools"])
    publishing = "publishing" in features
    return {
        "HERETTO_AGENT_ID": text("agent_id"),
        "HERETTO_SUGGEST_ONLY": "true" if options.get("suggest_only") else None,
        "HERETTO_OWN_STATUSES": (
            None
            if [s.casefold() for s in own] == DEFAULT_OWN_STATUSES
            else ",".join(own)
        ),
        "HERETTO_PROTECT_STATUS": ",".join(listed("protect_status")) or None,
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
        "HERETTO_ACCOUNT": given("account"),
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
            )
        )
    changes.update(option_changes(form.get("options") or {}))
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


def _field_of(message: str) -> Optional[str]:
    for name in (*MANAGED_KEYS, "HERETTO_POLICY_FILE", "HERETTO_DISABLE_TOOLS"):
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
                err["msg"].removeprefix("Value error, "),
                str(err["loc"][0]).upper() if err["loc"] else None,
            )
            for err in e.errors()
        ]
    except (ConfigError, PolicyError, ValueError) as e:
        return [Problem(str(e), _field_of(str(e)))]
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
        heretto_account=conn.account,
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
    def _key(conn: Connection) -> str:
        token = hashlib.sha256((conn.token or "<keychain>").encode()).hexdigest()
        return f"{conn.address}|{conn.account.casefold()}|{token}"

    async def call(self, conn: Connection, use: Callable[[HerettoCCMSClient], Any]):
        key = self._key(conn)
        if key in self._refused:
            raise CredentialsRefused(
                "Heretto refused this account and token. Check them and enter the "
                "token again before trying (5 refused sign-ins lock the account "
                "for 30 minutes)."
            )
        client, close = await self.factory(conn)
        try:
            return await use(client)
        except CredentialsRefused:
            self._refused.add(key)
            raise CredentialsRefused(
                "Heretto refused this account and token. Check them and enter the "
                "token again (5 refused sign-ins lock the account for 30 minutes)."
            ) from None
        finally:
            if close:
                await client.aclose()


# Apps to connect


def _executable() -> str:
    found = shutil.which("heretto-ccms-mcp")
    if found:
        return found
    beside = Path(sys.executable).parent / (
        "heretto-ccms-mcp.exe" if os.name == "nt" else "heretto-ccms-mcp"
    )
    return str(beside)


def desktop_config_path() -> Path:
    if sys.platform == "darwin":
        return (
            Path.home()
            / "Library/Application Support/Claude/claude_desktop_config.json"
        )
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", "")) / "Claude/claude_desktop_config.json"
    return Path.home() / ".config/Claude/claude_desktop_config.json"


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
    return [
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
            "can_connect": shutil.which("claude") is not None,
            "command": [
                "claude",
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
            "can_connect": shutil.which("codex") is not None,
            "command": [
                "codex",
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


def connect_desktop(env_file: Path, path: Optional[Path] = None) -> dict:
    """Add this server to Claude Desktop's config, after a backup. Other
    entries are kept as they are."""
    path = path or desktop_config_path()
    data: dict = {}
    backup = None
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8") or "{}")
        except ValueError:
            raise ValueError(
                f"{path} isn't valid JSON, so it wasn't changed. Fix it, or add "
                "the snippet by hand."
            ) from None
        if not isinstance(data, dict):
            raise ValueError(f"{path} isn't a JSON object, so it wasn't changed")
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.{stamp}.bak")
        shutil.copy2(path, backup)
    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError(f"mcpServers in {path} isn't an object; it wasn't changed")
    servers[SERVER_NAME] = {
        "command": _executable(),
        "env": {"HERETTO_ENV_FILE": str(env_file)},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return {
        "ok": True,
        "message": f"Added to {path}. Quit Claude Desktop completely and open it "
        "again.",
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
    "branch": "Edits directly in the branch you choose below. Never changes "
    "published documents.",
    "maintainer": "Edits anywhere the account can, except published documents. "
    "Can also publish and start translation jobs.",
}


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
        except Exception:  # an invalid file: the server would refuse it too
            continue
        result.append(
            {
                "id": path.stem,
                "name": profile.name,
                "description": profile.description or "Your own setup.",
                "needs": list(profile.needs),
                "beta": sorted(profile.tools("enable_tools")),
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
    own = _names(values.get("HERETTO_OWN_STATUSES")) or list(DEFAULT_OWN_STATUSES)
    enabled = set(_names(values.get("HERETTO_ENABLE_TOOLS")))
    features = [
        f["id"] for f in BETA_FEATURES if set(f["tools"]) & enabled
    ]  # any of a feature's tools on shows it ticked
    org = values.get("HERETTO_ORG", "")
    account = values.get("HERETTO_ACCOUNT", "")
    token_stored = False
    if org and account:
        conn = Connection(org, values.get("HERETTO_BASE_URL"), account, None)
        with contextlib.suppress(Exception):
            from .keychain import load_token

            token_stored = bool(load_token(conn.address, account))
    token_in_file = bool(file_values.get("HERETTO_API_TOKEN"))
    return {
        "env_file": _shown(env_file),
        "env_file_exists": env_file.exists(),
        "fixed": sorted(environment),
        "policy_file": values.get("HERETTO_POLICY_FILE"),
        "connection": {
            "org": org,
            "base_url": values.get("HERETTO_BASE_URL", ""),
            "account": account,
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
            "suggest_only": values.get("HERETTO_SUGGEST_ONLY", "").lower() == "true",
            "own_statuses": own,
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
        "clients": detect_clients(env_file),
    }


# The web app


@dataclass
class _Session:
    secret: Optional[str]  # the address's one-time secret, until used
    cookie: str = field(default_factory=lambda: secrets.token_urlsafe(32))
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

    def trusted(request: Request, api: bool) -> Optional[Response]:
        if request.headers.get("host") != host:
            return _refuse(403, "Wrong host")
        sent_origin = request.headers.get("origin")
        if sent_origin is not None and sent_origin != origin:
            return _refuse(403, "Wrong origin")
        if api:
            cookie = request.cookies.get(COOKIE)
            if not cookie or not secrets.compare_digest(cookie, session.cookie):
                return _refuse(401, "This settings page has closed. Open it again.")
            if request.headers.get(HEADER) != "1":
                return _refuse(403, "Missing header")
        session.last_used = time.monotonic()
        return None

    async def page(request: Request) -> Response:
        refused = trusted(request, api=False)
        if refused:
            return refused
        given = request.query_params.get("k")
        if given is not None:
            if session.secret is None or not secrets.compare_digest(
                given, session.secret
            ):
                return _security_headers(HTMLResponse(_closed_page(), status_code=403))
            session.secret = None  # one time only
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(
                COOKIE,
                session.cookie,
                httponly=True,
                samesite="strict",
                path="/",
            )
            return _security_headers(response)
        cookie = request.cookies.get(COOKIE)
        if not cookie or not secrets.compare_digest(cookie, session.cookie):
            return _security_headers(HTMLResponse(_closed_page(), status_code=403))
        nonce = secrets.token_urlsafe(16)
        html = (
            resources.files(__package__)
            .joinpath("ui/settings.html")
            .read_text(encoding="utf-8")
            .replace("{{nonce}}", nonce)
        )
        return _security_headers(HTMLResponse(html), nonce)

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
        account = value("HERETTO_ACCOUNT", "account")
        if not org or not account:
            raise ConfigError("Enter the organization and the agent's account first")
        token = given.get("token")
        return Connection(
            org,
            value("HERETTO_BASE_URL", "base_url"),
            account,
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
            config = await client.org_config()
            return {
                "statuses": [
                    {"name": s.name, "label": s.label, "editing": s.editing}
                    for s in config.statuses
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
            problems = [Problem(str(e), _field_of(str(e)))]
        return {"ok": not problems, "problems": [p.as_json() for p in problems]}

    async def save(request, body):
        try:
            changes, after, problems = await planned(body)
        except PolicyError as e:
            problems = [Problem(str(e), _field_of(str(e)))]
            changes, after = {}, {}
        if problems:
            return {"ok": False, "problems": [p.as_json() for p in problems]}
        token = ((body.get("form") or {}).get("connection") or {}).get("token")
        stored_in = None
        if isinstance(token, str) and token.strip():
            from .keychain import store_token

            conn = Connection(
                after["HERETTO_ORG"],
                after.get("HERETTO_BASE_URL"),
                after["HERETTO_ACCOUNT"],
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


def _closed_page() -> str:
    return (
        "<!doctype html><meta charset=utf-8><title>Settings closed</title>"
        "<h1>This settings page has closed</h1><p>For your security, each "
        "address works once and only on this computer. Open the settings again "
        "with <code>heretto-ccms-mcp configure</code>, or from the Heretto panel "
        "in Claude.</p>"
    )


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
        f"http://127.0.0.1:{port}/?k={secret}", server, task, watcher, session
    )


def main(argv: list[str], out=print, open_browser=webbrowser.open) -> int:
    """``heretto-ccms-mcp configure``: open the settings page and wait."""

    async def run() -> int:
        app = await start()
        out("Heretto CCMS settings are open in your browser.")
        out("If the browser didn't open, paste this address into it:")
        out(f"  {app.url}")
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
