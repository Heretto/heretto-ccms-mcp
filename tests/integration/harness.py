"""Building blocks for integration tests against a live Heretto instance.

Everything a test writes lands in its own folder under a per-run folder in the
configured sandbox, and the live client's safety policy only allows writes
there. See tests/integration/README.md.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional, TypeVar
from xml.sax.saxutils import escape

import httpx
import mcp.types as types
import pytest

from heretto_ccms_mcp.client import HerettoCCMSClient

T = TypeVar("T")

REPO_ROOT = Path(__file__).resolve().parents[2]

BACKOFF = 1.5
MAX_INTERVAL = 15
CONNECTION_FAILURE = re.compile(r"net::ERR_|Connection refused|Could not reach Heretto")

ENV_VARS = {
    "base_url": "HERETTO_TEST_BASE_URL",
    "org": "HERETTO_TEST_ORG",
    "account": "HERETTO_TEST_ACCOUNT",
    "api_token": "HERETTO_TEST_API_TOKEN",
    "sandbox_folder": "HERETTO_TEST_FOLDER_UUID",
}


@dataclass(frozen=True)
class LiveConfig:
    base_url: str
    org: str
    account: str
    api_token: str
    sandbox_folder: str  # UUID of the folder all test writes go under


def load_config() -> tuple[Optional[LiveConfig], str]:
    """Read HERETTO_TEST_* from the environment, falling back to an env file.

    The file is ``HERETTO_TEST_ENV_FILE`` or ``testing.env`` in the repo root.
    Returns (config, "") or (None, reason it is unavailable).
    """
    values = {key: os.environ.get(var) for key, var in ENV_VARS.items()}
    env_file = Path(os.environ.get("HERETTO_TEST_ENV_FILE", REPO_ROOT / "testing.env"))
    if not all(values.values()) and env_file.is_file():
        file_values = {}
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                file_values[key.strip()] = value.strip()
        for key, var in ENV_VARS.items():
            values[key] = values[key] or file_values.get(var)
    missing = [ENV_VARS[k] for k, v in values.items() if not v]
    if missing:
        return None, f"integration config missing: {', '.join(missing)}"
    values["base_url"] = values["base_url"].rstrip("/")
    return LiveConfig(**values), ""


def load_reviewer() -> tuple[Optional[str], Optional[str]]:
    """The second test account (HERETTO_TEST_REVIEWER_ACCOUNT and _TOKEN),
    which plays a person reviewing the agent's work, or (None, None)."""
    names = ("HERETTO_TEST_REVIEWER_ACCOUNT", "HERETTO_TEST_REVIEWER_TOKEN")
    values = [os.environ.get(name) for name in names]
    env_file = Path(os.environ.get("HERETTO_TEST_ENV_FILE", REPO_ROOT / "testing.env"))
    if not all(values) and env_file.is_file():
        found = {}
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                found[key.strip()] = value.strip()
        values = [v or found.get(name) for v, name in zip(values, names)]
    return values[0] or None, values[1] or None


def safe_name(text: str, limit: int = 60) -> str:
    """A folder/file-name-safe version of ``text``."""
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-")[:limit] or "x"


def run_id() -> str:
    return time.strftime("it-%Y%m%d-%H%M%S-", time.gmtime()) + os.urandom(2).hex()


async def eventually(
    check: Callable[[], Awaitable[T]],
    *,
    timeout: float = 90,
    interval: float = 3,
    what: str = "condition",
) -> T:
    """Retry ``check`` until it returns a truthy value or raises no AssertionError.

    For eventually-consistent results such as search indexing. The waits grow,
    and any error but an AssertionError ends the wait at once.
    """
    deadline = time.monotonic() + timeout
    last_error: Optional[BaseException] = None
    while True:
        try:
            result = await check()
            if result:
                return result
        except AssertionError as e:
            last_error = e
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"Timed out after {timeout}s waiting for {what}"
            ) from last_error
        await asyncio.sleep(interval)
        interval = min(interval * BACKOFF, MAX_INTERVAL)


def lost_connection(error: Optional[BaseException]) -> bool:
    """Whether this failure, or what caused it, was a connection failing."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, httpx.TransportError):
            return True
        if CONNECTION_FAILURE.search(str(error)):
            return True
        error = error.__cause__ or error.__context__
    return False


class ConnectionWatch:
    """Ends a run after a few connection failures in a row: the rest of the
    tests can't tell us anything, and shouldn't keep trying."""

    def __init__(self, limit: int = 3):
        self.limit = limit
        self.failures = 0

    def saw(self, passed: bool, error: Optional[BaseException]) -> bool:
        """Note a result. True when the run should stop."""
        if passed:
            self.failures = 0
        elif lost_connection(error):
            self.failures += 1
        return self.failures >= self.limit


# DITA content


def dita_topic(topic_id: str, title: str, body: str = "") -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
        f'<topic id="{escape(topic_id)}"><title>{escape(title)}</title>'
        f"<body><p>{escape(body)}</p></body></topic>"
    ).encode()


def dita_map(title: str, hrefs: list[str]) -> bytes:
    refs = "".join(f'<topicref href="{escape(h)}"/>' for h in hrefs)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">\n'
        f"<map><title>{escape(title)}</title>{refs}</map>"
    ).encode()


# Workspace


@dataclass
class Sandbox:
    """A folder of the live repository that one test owns."""

    client: HerettoCCMSClient
    folder_id: str
    path: str  # repository path, branch/repo/documents/...
    org: str

    @property
    def search_uri(self) -> str:
        return f"/db/organizations/{self.org}/repositories/{self.path}/"

    async def subfolder(self, name: str) -> "Sandbox":
        folder_id = await self.client.create_folder(self.folder_id, safe_name(name))
        return Sandbox(
            self.client, folder_id, f"{self.path}/{safe_name(name)}", self.org
        )

    async def create_topic(
        self,
        name: str,
        title: str,
        body: str = "",
        commit_id: Optional[str] = None,
        metadata: Optional[dict[str, str]] = None,
    ) -> str:
        topic_id = safe_name(name.rsplit(".", 1)[0])
        return await self.client.create_document(
            self.folder_id,
            name,
            dita_topic(topic_id, title, body),
            metadata=metadata,
            commit_id=commit_id,
        )

    async def create_map(self, name: str, title: str, hrefs: list[str]) -> str:
        return await self.client.create_document(
            self.folder_id, name, dita_map(title, hrefs)
        )

    async def metadata(self, resource_id: str) -> dict[str, str]:
        """A resource's metadata as a flat {name: value} dict."""
        info = await self.client.get_document_info(resource_id)
        metas = (info.get("metadata") or {}).get("meta") or []
        if isinstance(metas, dict):
            metas = [metas]
        return {m["name"]: m.get("_text", "") for m in metas}


# MCP tool layer


class ToolError(Exception):
    """A tool call returned isError=True."""


class Tools:
    """Calls MCP tools through the server's real request handler."""

    def __init__(self, server_module):
        self._server = server_module

    async def list(self) -> list[str]:
        return [t.name for t in await self._server.handle_list_tools()]

    async def call(self, tool: str, /, **arguments: Any) -> Any:
        handler = self._server.server.request_handlers[types.CallToolRequest]
        request = types.CallToolRequest(
            method="tools/call",
            params=types.CallToolRequestParams(name=tool, arguments=arguments),
        )
        result = (await handler(request)).root
        text = result.content[0].text if result.content else ""
        if result.isError:
            raise ToolError(text)
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text


LOCKOUT_ADVICE = (
    "Heretto refused the {who} account's credentials (HTTP 401). Stopping the "
    "whole run: every further attempt counts as a bad sign-in, and Heretto "
    "locks an account for 30 minutes after 5 of them, even for a correct "
    "token. Check the token in testing.env, make sure nothing else (Claude "
    "Desktop, another session) is using an old token for that account, wait "
    "out any lockout, then run again."
)


def check_account(base_url: str, account: str, token: str, who: str) -> None:
    """One sign-in check before a run; stops the whole pytest session on 401
    instead of letting every test fail against a locked account."""
    response = httpx.get(
        f"{base_url}/rest/branches/", auth=(account, token), timeout=30
    )
    if response.status_code == 401:
        pytest.exit(LOCKOUT_ADVICE.format(who=who), returncode=2)
    response.raise_for_status()
