"""A colleague on the second (reviewer) account, for stories' setup and for
acting between two agent sessions.

Leaves suggestions and draft comments in their own name, takes locks, sets
statuses and works the Review panel (replies, accepts and rejects), the way a
person working alongside the agent would. Uses the server's own client and
review-markup code, with writes allowed only under the branch's seed folder.
"""

from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.comments import read_threads
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.docmodel import DocSession
from heretto_ccms_mcp.editing import add_draft_comment, anchor_comment, suggest
from heretto_ccms_mcp.policy import PolicyConfig, build_policy
from heretto_ccms_mcp.state import now
from heretto_ccms_mcp.tracking import resolve
from heretto_ccms_mcp.workflow import _flat_metadata
from heretto_ccms_mcp.xmltree import serialize
from tests.e2e_corpus.loader import SEED_FOLDERS
from tests.integration.harness import REPO_ROOT, load_config


def reviewer_credentials() -> tuple[str, str]:
    values = dict(os.environ)
    env_file = Path(os.environ.get("HERETTO_TEST_ENV_FILE", REPO_ROOT / "testing.env"))
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values.setdefault(key.strip(), value.strip())
    account = values.get("HERETTO_TEST_REVIEWER_ACCOUNT")
    token = values.get("HERETTO_TEST_REVIEWER_TOKEN")
    if not (account and token):
        raise RuntimeError("HERETTO_TEST_REVIEWER_ACCOUNT and _TOKEN are needed")
    return account, token


class Colleague:
    def __init__(self, copy):
        self.copy = copy
        self.account, self._token = reviewer_credentials()
        self.locked: list[str] = []
        self.client: HerettoCCMSClient | None = None

    async def __aenter__(self) -> "Colleague":
        config, reason = load_config()
        if config is None:
            raise RuntimeError(reason)
        self.client = HerettoCCMSClient(
            Settings(
                _env_file=None,
                heretto_org=config.org,
                heretto_account=self.account,
                heretto_api_token=self._token,
                heretto_base_url=config.base_url,
            )
        )
        self.client.policy = await build_policy(
            PolicyConfig(
                version=1,
                access="write",
                default_access="read",
                scope=[{"folder": SEED_FOLDERS[self.copy.branch], "access": "write"}],
            ),
            config.org,
            self.client.resolve_folder_uri,
        )
        return self

    async def __aexit__(self, *exc) -> None:
        await self.client.aclose()

    def _id(self, name: str) -> str:
        return self.copy.ids[name]

    async def _rewrite(self, name: str, change) -> None:
        content = await self.client.get_document_content(self._id(name))
        session = change(DocSession(content))
        await self.client.update_document_content(
            self._id(name), serialize(session.doc).encode("utf-8")
        )

    async def suggest(self, name: str, find: str, replace_with: str) -> None:
        """A tracked change in the colleague's name."""
        await self._rewrite(
            name, lambda s: suggest(s, find, replace_with, self.account)[0]
        )

    async def comment(self, name: str, after: str, text: str) -> str:
        """A draft comment in the colleague's name, right after ``after``."""
        comment_id = f"dc-{uuid.uuid4().hex[:12]}"
        await self._rewrite(
            name,
            lambda s: add_draft_comment(
                s, after, text, self.account, now(), comment_id
            ),
        )
        return comment_id

    async def review_comment(self, name: str, find: str, text: str) -> str:
        """A Review panel comment on exact text, as a person leaves one in
        Heretto: the store record, then its anchor in the content."""
        record = await self.client.add_comment(self._id(name), text, find)
        millis = int(time.time() * 1000)
        await self._rewrite(
            name,
            lambda s: anchor_comment(s, find, record["id"], self.account, millis),
        )
        return record["id"]

    async def content(self, name: str) -> bytes:
        return await self.client.get_document_content(self._id(name))

    async def threads(self, name: str) -> list[dict]:
        """The document's Review panel threads, as list_comments shows them."""
        return await read_threads(self.client, self._id(name))

    async def reply(self, name: str, record_id: str, text: str) -> str:
        """A reply on a Review panel card (a comment's or a suggestion's)."""
        return (await self.client.add_comment_reply(self._id(name), record_id, text))[
            "id"
        ]

    async def decide(self, name: str, change_ids: list[str], accept: bool) -> None:
        """Accept or reject suggestions as the Review panel's card buttons do:
        the content change (committed), then each card's status accepted or
        rejected, then closed, which archives it."""
        content = await self.client.get_document_content(self._id(name))
        session = DocSession(content)
        for change_id in change_ids:
            resolve(session.doc.root, change_id, accept)
        message = f"{'Accept' if accept else 'Reject'} suggestion"
        commit = await self.client.open_commit(message)
        await self.client.update_document_content(
            self._id(name), serialize(session.doc).encode("utf-8"), commit_id=commit
        )
        await self.client.finalize_commit(commit, message)
        status = "accepted" if accept else "rejected"
        for change_id in change_ids:
            await self.client.set_comment_status(self._id(name), change_id, status)
            await self.client.set_comment_status(self._id(name), change_id, "closed")

    async def lock(self, name: str) -> None:
        """Hold an exclusive lock, as a colleague editing the document would."""
        await self.client.add_lock(self._id(name))
        self.locked.append(name)

    async def release_all(self) -> None:
        for name in self.locked:
            try:
                await self.client.remove_lock(self._id(name))
            except Exception:  # noqa: BLE001 - best effort; reported by the run
                pass
        self.locked = []

    async def set_status(self, name: str, status: str) -> None:
        await self.client.update_metadata(self._id(name), {"status": status})

    async def status(self, name: str) -> str | None:
        """The document's stored status."""
        info = await self.client.get_document_info(self._id(name))
        return _flat_metadata(info).get("status")
