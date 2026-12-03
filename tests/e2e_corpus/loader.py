"""Load the corpus into a branch on the test tenant.

    python -m tests.e2e_corpus.loader e2e-working [--name NAME]

Creates a run folder under the branch's seed folder, uploads base/ into it
(topics, maps and ditavals as one commit, images in images/), then reads
back Heretto's validity and broken-link flags for every DITA file. Writes go
through the server's own client and policy: only inside the seed folder.

Uses the integration settings (HERETTO_TEST_*, see tests/integration/README.md).
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.policy import PolicyConfig, build_policy
from heretto_ccms_mcp.workflow import _flat_metadata
from tests.integration.harness import load_config, load_reviewer

BASE = Path(__file__).parent / "base"

# Each branch's seed folder (docs/internal/launch-test-plan.md, section 3).
SEED_FOLDERS = {
    "e2e-working": "d382dabd-d6c4-4c76-9656-11b3dbf8ce67",
    "e2e-production": "90d8e7ef-a828-4853-8fce-eb2181f26b7c",
}
MIME = {
    ".dita": "application/xml",
    ".ditamap": "application/xml",
    ".ditaval": "application/xml",
    ".png": "image/png",
}
DITA = (".dita", ".ditamap")
CONCURRENCY = 6


@dataclass
class Loaded:
    branch: str
    folder_id: str
    path: str
    ids: dict = field(default_factory=dict)  # file name (images/x.png too) -> id
    problems: list = field(default_factory=list)
    # Each DITA file as Heretto stored it right after loading (Heretto
    # normalizes content, so later comparisons start from this).
    stored: dict = field(default_factory=dict)


def corpus_files() -> list[Path]:
    return sorted(p for p in BASE.rglob("*") if p.is_file() and p.suffix in MIME)


def corpus() -> dict[str, bytes]:
    """The base corpus: relative path (images/x.png for images) -> content."""
    return {p.relative_to(BASE).as_posix(): p.read_bytes() for p in corpus_files()}


async def scoped_client(
    seed_folder: str, as_colleague: bool = False
) -> HerettoCCMSClient:
    """A client that may write only in ``seed_folder``: the agent's test
    account, or with ``as_colleague`` the reviewer account if one is set (so
    the content is a colleague's, as in real work, not the agent's own)."""
    config, reason = load_config()
    if config is None:
        raise SystemExit(reason)
    account, token = config.account, config.api_token
    if as_colleague:
        reviewer, reviewer_token = load_reviewer()
        if reviewer and reviewer_token:
            account, token = reviewer, reviewer_token
    settings = Settings(
        _env_file=None,
        heretto_org=config.org,
        heretto_account=account,
        heretto_api_token=token,
        heretto_base_url=config.base_url,
    )
    client = HerettoCCMSClient(settings)
    client.policy = await build_policy(
        PolicyConfig(
            version=1,
            access="write",
            default_access="read",
            scope=[{"folder": seed_folder, "access": "write"}],
        ),
        config.org,
        client.resolve_folder_uri,
    )
    return client


async def load(
    branch: str,
    name: str | None = None,
    files: dict[str, bytes] | None = None,
    as_colleague: bool = False,
) -> Loaded:
    """Upload ``files`` (default: the base corpus) into a new run folder, with
    ``as_colleague``, as the reviewer account (see scoped_client)."""
    files = corpus() if files is None else files
    seed = SEED_FOLDERS[branch]
    name = name or datetime.now(timezone.utc).strftime("corpus-%Y-%m-%d-%H-%M-%S")
    client = await scoped_client(seed, as_colleague)
    try:
        folder_id = await client.create_folder(seed, name)
        path = await client.resolve_folder_uri(folder_id)
        loaded = Loaded(branch, folder_id, path)
        images = await client.create_folder(folder_id, "images")
        commit = await client.open_commit(f"Load the end-to-end corpus ({name})")
        limit = asyncio.Semaphore(CONCURRENCY)

        async def upload(relative: str, content: bytes) -> None:
            parent = images if relative.startswith("images/") else folder_id
            suffix = Path(relative).suffix
            async with limit:
                loaded.ids[relative] = await client.create_document(
                    parent,
                    Path(relative).name,
                    content,
                    MIME[suffix],
                    commit_id=None if suffix == ".png" else commit,
                )

        await asyncio.gather(*(upload(r, c) for r, c in sorted(files.items())))
        await client.finalize_commit(commit)
        loaded.problems = await validity(client, loaded)
        loaded.stored = await read_back(client, loaded.ids)
        return loaded
    finally:
        await client.aclose()


async def validity(client: HerettoCCMSClient, loaded: Loaded) -> list[str]:
    """Heretto's verdict on every DITA file, once everything is uploaded."""
    limit = asyncio.Semaphore(CONCURRENCY)

    async def check(name: str, doc_id: str) -> list[str]:
        async with limit:
            info = await client.get_document_info(doc_id)
        meta = _flat_metadata(info)
        found = []
        if meta.get("is-valid") != "true":
            reason = meta.get("validation-err-msg") or "not validated"
            found.append(f"{name}: invalid ({reason})")
        if meta.get("__has_broken_links") == "true":
            found.append(f"{name}: broken links")
        return found

    results = await asyncio.gather(
        *(check(n, i) for n, i in loaded.ids.items() if n.endswith(DITA))
    )
    return sorted(p for r in results for p in r)


async def read_back(client: HerettoCCMSClient, ids: dict) -> dict[str, bytes]:
    """The current content of every DITA file in ``ids``."""
    limit = asyncio.Semaphore(CONCURRENCY)

    async def read(name: str, doc_id: str) -> tuple[str, bytes]:
        async with limit:
            return name, await client.get_document_content(doc_id)

    pairs = await asyncio.gather(
        *(read(n, i) for n, i in ids.items() if n.endswith(DITA))
    )
    return dict(pairs)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("branch", choices=sorted(SEED_FOLDERS))
    parser.add_argument("--name")
    args = parser.parse_args(argv)
    loaded = asyncio.run(load(args.branch, args.name))
    print(f"Loaded {len(loaded.ids)} files into {loaded.path} ({loaded.folder_id})")
    for problem in loaded.problems:
        print(problem)
    print(f"{len(loaded.problems)} problems")
    return 1 if loaded.problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
