"""Run a story: load the corpus, run the agent, read back, grade, report.

Each run gets fresh copies of the corpus (one per branch the story needs) and
its own folder under .agent-e2e-runs/ holding the agent's tool stream, its
work audit log and report.json. The agent runs headless Claude Code with only
the Heretto tools, able to read and write nothing but the run's copies.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from heretto_ccms_mcp.server import BETA_TOOLS
from tests.e2e_corpus import loader
from tests.integration.harness import REPO_ROOT, load_config

from .colleague import Colleague
from .model import Copy, Outcome, Story

STYLE_GUIDE = REPO_ROOT / "examples" / "style-guide.md"
RUNS = REPO_ROOT / ".agent-e2e-runs"
PHASE_TIMEOUT = int(os.environ.get("HERETTO_E2E_PHASE_TIMEOUT", 45 * 60))
MAX_TURNS = os.environ.get("HERETTO_E2E_MAX_TURNS", "200")
MAX_BUDGET = os.environ.get("HERETTO_E2E_MAX_BUDGET", "6")
DEFAULT_PLACE = "the documentation"



STORY_ASKS = """
# The stories test the agent's work once these are allowed; asking the
# person can't happen in a non-interactive run (HERETTO_ASK_WITH=app, and
# claude -p can't ask), so they would only be refused.
[actions]
resolve_suggestion = "allow"
archive_comment = "allow"
rewrite_document = "allow"
publish = "allow"
translation = "allow"
"""

class StoryRun:
    def __init__(self, story: Story):
        self.story = story
        config, reason = load_config()
        if config is None:
            raise RuntimeError(reason)
        self.config = config
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H-%M-%S")
        self.name = f"{story.id}-{stamp}"
        self.dir = RUNS / self.name
        self.dir.mkdir(parents=True)
        self.dir.chmod(0o700)
        self.copies: dict[str, Copy] = {}
        self.setup_result: dict = {}
        self.locked: list[str] = []

    # Setting up

    def load(self) -> None:
        base = loader.corpus()
        for branch, folder in self.story.existing.items():
            self.copies[branch] = asyncio.run(_existing(branch, folder))
        for branch, overlay in self.story.copies.items():
            if branch in self.story.existing:
                continue
            files = overlay(base) if overlay else base
            # Loaded as a colleague: the corpus is other people's content, as
            # in real work, so the agent's own-draft rule applies only to what
            # it creates.
            loaded = asyncio.run(
                loader.load(branch, self.name, files, as_colleague=True)
            )
            if loaded.problems:
                raise RuntimeError(
                    f"{branch}: the corpus didn't load cleanly: {loaded.problems}"
                )
            self.copies[branch] = Copy(
                branch, loaded.folder_id, loaded.path, loaded.ids, loaded.stored
            )
        if self.story.setup:
            asyncio.run(self._setup())

    async def _setup(self) -> None:
        first = next(iter(self.copies.values()))
        async with Colleague(first) as colleague:
            try:
                self.setup_result = await self.story.setup(colleague) or {}
            finally:
                self.locked = list(colleague.locked)
        # What the agent finds is the corpus after the colleague's changes.
        client = await loader.scoped_client(loader.SEED_FOLDERS[first.branch])
        try:
            first.before = await loader.read_back(client, first.ids)
        finally:
            await client.aclose()

    def release(self) -> None:
        """Release the colleague's locks, whatever happened in the run."""
        if not self.locked:
            return

        async def release():
            first = next(iter(self.copies.values()))
            async with Colleague(first) as colleague:
                colleague.locked = list(self.locked)
                await colleague.release_all()

        asyncio.run(release())
        self.locked = []

    def locations(self) -> str:
        lines = []
        for branch, copy in self.copies.items():
            place = self.story.places.get(branch, DEFAULT_PLACE)
            lines.append(f"- {place}: the folder {copy.path} (branch {branch})")
        return "\n" + "\n".join(lines) if len(lines) > 1 else lines[0][2:]

    def prompt(self) -> str:
        return self.story.framing.format(
            locations=self.locations(), trigger=self.story.trigger
        )

    def _server_config(self) -> Path:
        """Policy: read and write only the run's copies."""
        policy = self.dir / "policy.toml"
        scopes = "".join(
            f'\n[[scope]]\nfolder = "{c.folder_id}"\naccess = "write"\n'
            for c in self.copies.values()
        )
        policy.write_text(
            f'version = 1\naccess = "write"\ndefault_access = "none"\n{STORY_ASKS}\n{scopes}'
            + (f"\n{self.story.policy}\n" if self.story.policy else "")
        )
        env = {
            "HERETTO_BASE_URL": self.config.base_url,
            "HERETTO_ORG": self.config.org,
            "HERETTO_ACCOUNT": self.config.account,
            "HERETTO_API_TOKEN": self.config.api_token,
            "HERETTO_POLICY_FILE": str(policy),
            "HERETTO_AGENT_ID": f"story-{self.story.id}",
            "HERETTO_ACCOUNTABLE_USER": "story-owner@example.com",
            "HERETTO_STATE_DIR": str(self.dir / "state"),
            "HERETTO_STYLE_GUIDE": str(STYLE_GUIDE),
            "HERETTO_ENABLE_TOOLS": ",".join(sorted(BETA_TOOLS)),
            # Never a dialog or browser page on the machine running the tests.
            "HERETTO_ASK_WITH": "app",
        }
        if self.story.publish_scenarios:
            env["HERETTO_PUBLISH_SCENARIOS"] = ",".join(self.story.publish_scenarios)
        env_file = self.dir / "agent.env"
        env_file.touch(mode=0o600)
        env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
        mcp = self.dir / "mcp.json"
        mcp.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "heretto-ccms": {
                            "command": sys.executable,
                            "args": ["-m", "heretto_ccms_mcp"],
                            "env": {
                                "HERETTO_ENV_FILE": str(env_file),
                                "PYTHONPATH": str(REPO_ROOT / "src"),
                            },
                        }
                    }
                }
            )
        )
        return mcp

    # Running the agent

    def run_agent(self) -> dict:
        """Run the story's session, and its follow-up session if it has one."""
        started = time.time()
        prompts = [self.prompt()]
        if self.story.follow_up:
            prompts.append(self.story.follow_up.format(locations=self.locations()))
        codes = [self._session(1, prompts[0])]
        if self.story.between:
            asyncio.run(self._between())
        if len(prompts) > 1 and not self.setup_result.get("between", {}).get("stop"):
            codes.append(self._session(2, prompts[1]))
        return {"minutes": round((time.time() - started) / 60, 1), "exit": codes}

    async def _between(self) -> None:
        """The colleague acts on the first session's work (reviews it, say)."""
        first = next(iter(self.copies.values()))
        async with Colleague(first) as colleague:
            try:
                result = await self.story.between(colleague) or {}
            finally:
                self.locked += [n for n in colleague.locked if n not in self.locked]
        self.setup_result["between"] = result

    def _session(self, number: int, prompt: str) -> int:
        mcp = self._server_config()
        workdir = self.dir / f"cwd-{number}"
        workdir.mkdir()
        command = [
            shutil.which("claude"),
            "-p",
            prompt,
            "--mcp-config",
            str(mcp),
            "--strict-mcp-config",
            "--tools",
            "",
            "--allowedTools",
            "mcp__heretto-ccms",
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-turns",
            MAX_TURNS,
            "--max-budget-usd",
            MAX_BUDGET,
        ]
        if os.environ.get("HERETTO_E2E_MODEL"):
            command += ["--model", os.environ["HERETTO_E2E_MODEL"]]
        (self.dir / f"prompt-{number}.txt").write_text(prompt)
        try:
            done = subprocess.run(
                command,
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=PHASE_TIMEOUT,
                # The server refuses unknown HERETTO_ names, such as the
                # harness's own settings, and would inherit them.
                env={
                    k: v for k, v in os.environ.items() if not k.startswith("HERETTO_")
                },
            )
        finally:
            (self.dir / "agent.env").unlink(missing_ok=True)  # holds a live token
        (self.dir / f"stream-{number}.jsonl").write_text(done.stdout)
        (self.dir / f"stderr-{number}.txt").write_text(done.stderr)
        return done.returncode

    def _stream(self) -> tuple[list, dict]:
        """Heretto tool calls in order, and the final result message."""
        calls, result, cost = [], {}, 0.0
        lines = []
        for stream in sorted(self.dir.glob("stream-*.jsonl")):
            lines += stream.read_text().splitlines()
        for line in lines:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if message.get("type") == "result":
                result = message  # the last session's answer
                cost += message.get("total_cost_usd") or 0
            for block in (message.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    if block.get("name", "").startswith("mcp__heretto-ccms__"):
                        calls.append((block["name"], block.get("input") or {}))
        return calls, {**result, "total_cost_usd": cost}

    def _audit(self) -> list:
        events = []
        for log in sorted((self.dir / "state" / "work").glob("*.jsonl")):
            events += [
                json.loads(line) for line in log.read_text().splitlines() if line
            ]
        return events

    # Reading back and grading

    def read_back(self) -> None:
        async def read_all():
            for copy in self.copies.values():
                client = await loader.scoped_client(loader.SEED_FOLDERS[copy.branch])
                try:
                    ids = await _dita_ids(client, copy.folder_id)
                    copy.ids.update(ids)
                    copy.after = await loader.read_back(client, ids)
                finally:
                    await client.aclose()

        asyncio.run(read_all())

    def outcome(self) -> Outcome:
        calls, result = self._stream()
        return Outcome(
            story=self.story,
            copies=self.copies,
            answer=result.get("result", ""),
            calls=calls,
            audit=self._audit(),
            cost_usd=result.get("total_cost_usd"),
            setup=self.setup_result,
            agent_account=self.config.account,
        )

    def save_content(self) -> None:
        """Keep each copy's content, before and after, so the run can be
        regraded offline (regrade.py) when a grader changes."""
        for copy in self.copies.values():
            for side, files in (("before", copy.before), ("after", copy.after)):
                folder = self.dir / "content" / copy.branch / side
                folder.mkdir(parents=True, exist_ok=True)
                for name, content in files.items():
                    (folder / name).write_bytes(content)
            (self.dir / "content" / copy.branch / "copy.json").write_text(
                json.dumps(
                    {"folder_id": copy.folder_id, "path": copy.path, "ids": copy.ids}
                )
            )
        (self.dir / "setup.json").write_text(
            json.dumps(
                {"setup": self.setup_result, "agent_account": self.config.account}
            )
        )

    async def inspect(self, outcome: Outcome) -> dict:
        first = next(iter(self.copies.values()))
        client = await loader.scoped_client(loader.SEED_FOLDERS[first.branch])
        try:
            return await self.story.inspect(client, outcome) or {}
        finally:
            await client.aclose()

    def report(self, outcome: Outcome, problems: list[str], run: dict) -> dict:
        report = {
            "story": self.story.id,
            "title": self.story.title,
            "run": self.name,
            "model": os.environ.get("HERETTO_E2E_MODEL", "(CLI default)"),
            "passed": not problems,
            "problems": problems,
            "cost_usd": outcome.cost_usd,
            "minutes": run.get("minutes"),
            "tool_calls": len(outcome.calls),
            "tools_used": sorted(
                {n.removeprefix("mcp__heretto-ccms__") for n, _ in outcome.calls}
            ),
            "copies": {b: c.path for b, c in self.copies.items()},
            "answer": outcome.answer,
            **outcome.extra,
        }
        (self.dir / "report.json").write_text(json.dumps(report, indent=2))
        return report


async def _existing(branch: str, name: str) -> Copy:
    """A folder already under the branch's seed folder, as a Copy."""
    client = await loader.scoped_client(loader.SEED_FOLDERS[branch])
    try:
        ids = await _dita_ids(client, loader.SEED_FOLDERS[branch], folders=True)
        if name not in ids:
            raise RuntimeError(f"{branch}: no folder {name!r} under the seed folder")
        folder_id = ids[name]
        path = "/".join(
            client._path_from_xmldb_uri(await client.resolve_folder_uri(folder_id))
        )
        files = await _dita_ids(client, folder_id)
        return Copy(
            branch, folder_id, path, files, await loader.read_back(client, files)
        )
    finally:
        await client.aclose()


async def _dita_ids(client, folder_id: str, folders: bool = False) -> dict:
    """name -> id of every DITA file directly in the run folder."""
    listing = await client.get_folder(folder_id)
    children = listing.get("children") or {}
    items = []
    for kind in ("resource", "folder"):
        found = children.get(kind) or []
        items += found if isinstance(found, list) else [found]
    return {
        item.get("name"): item.get("id")
        for item in items
        if (
            item.get("_tag") == "folder"
            if folders
            else (item.get("name") or "").endswith((".dita", ".ditamap"))
        )
    }


def run_story(story: Story) -> dict:
    """Run one story end to end; returns its report."""
    run = StoryRun(story)
    try:
        run.load()
        info = run.run_agent()
    finally:
        run.release()
    run.read_back()
    run.save_content()
    outcome = run.outcome()
    if story.inspect:
        outcome.extra["inspect"] = asyncio.run(run.inspect(outcome))
        (run.dir / "inspect.json").write_text(json.dumps(outcome.extra["inspect"]))
    problems = story.grade(outcome)
    return run.report(outcome, problems, info)
