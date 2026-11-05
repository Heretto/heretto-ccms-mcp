"""The full content-operations scenario with real agents.

An author agent turns the ticket and its attachments into a map in Heretto. The
harness then plants one known style defect. A reviewer agent, on its own
account, reviews against the ticket and the style guide with draft comments and
suggestions. The author addresses every review item, publishes to PDF and
checks the output. Finally the delivered content is checked against the
ticket, the attachments and every style rule.

Runs only with ``pytest -m agent_e2e``. It needs the Claude Code CLI, the
integration settings, and a reviewer account (HERETTO_TEST_REVIEWER_ACCOUNT and
HERETTO_TEST_REVIEWER_TOKEN). A run takes tens of minutes and uses agent
tokens. Transcripts and a report go to ``.agent-e2e-runs/<run>/``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest

from heretto_ccms_mcp.reviews import draft_comments, reviews

from ..integration.harness import REPO_ROOT, load_config
from .checks import MAP, check, check_update, seeded_files
from .scenario import prompts
from .scenario.images import write_alarm_attachment, write_attachments

pytestmark = pytest.mark.agent_e2e

SCENARIO = Path(__file__).parent / "scenario"
TICKET = (SCENARIO / "ticket.md").read_text()
ALARM_TICKET = (SCENARIO / "ticket-alarm.md").read_text()
GOLDEN = Path(__file__).parent / "golden"
STYLE_GUIDE = REPO_ROOT / "examples" / "style-guide.md"
PDF_SCENARIO = os.environ.get("HERETTO_TEST_PDF_SCENARIO", "500009")
PHASE_TIMEOUT = int(os.environ.get("HERETTO_E2E_PHASE_TIMEOUT", 45 * 60))
MAX_TURNS = os.environ.get("HERETTO_E2E_MAX_TURNS", "200")
PLANTED = "Simply "


def _reviewer() -> tuple[str, str] | None:
    values = dict(os.environ)
    env_file = Path(os.environ.get("HERETTO_TEST_ENV_FILE", REPO_ROOT / "testing.env"))
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, _, value = line.partition("=")
                values.setdefault(key.strip(), value.strip())
    account = values.get("HERETTO_TEST_REVIEWER_ACCOUNT")
    token = values.get("HERETTO_TEST_REVIEWER_TOKEN")
    return (account, token) if account and token else None


class Run:
    """One scenario run: its Heretto folder, local files and agent sessions."""

    def __init__(self, config, reviewer, write_attachments=write_attachments):
        self.config = config
        self.reviewer = reviewer
        self.name = time.strftime("scenario-%Y%m%d-%H%M%S")
        self.dir = REPO_ROOT / ".agent-e2e-runs" / self.name
        self.dir.mkdir(parents=True)
        self.dir.chmod(0o700)
        self.http = httpx.Client(
            auth=httpx.BasicAuth(config.account, config.api_token), timeout=120
        )
        self.folder_id = self._create_folder(config.sandbox_folder, self.name)
        self.attachments = write_attachments(self.dir / "attachments")
        self.base_url = config.base_url
        self.log = []

    def _create_folder(self, parent: str, name: str) -> str:
        response = self.http.post(
            f"{self.config.base_url}/rest/all-files/{parent}",
            content=f"<folder><name>{name}</name></folder>",
            headers={"Content-Type": "application/xml"},
        )
        response.raise_for_status()
        return re.search(r'id="([^"]+)"', response.text).group(1)

    def _server_config(self, role: str, account: str, token: str, extra: dict) -> Path:
        """An env file and MCP client config for one agent, writing only in
        the run folder."""
        policy = self.dir / f"policy-{role}.toml"
        policy.write_text(
            'version = 1\naccess = "write"\ndefault_access = "none"\n\n'
            f'[[scope]]\nfolder = "{self.folder_id}"\naccess = "write"\n'
        )
        env = {
            "HERETTO_BASE_URL": self.config.base_url,
            "HERETTO_ORG": self.config.org,
            "HERETTO_ACCOUNT": account,
            "HERETTO_API_TOKEN": token,
            "HERETTO_POLICY_FILE": str(policy),
            "HERETTO_AGENT_ID": f"scenario-{role}",
            "HERETTO_STATE_DIR": str(self.dir / f"state-{role}"),
            "HERETTO_STYLE_GUIDE": str(STYLE_GUIDE),
            **extra,
        }
        env_file = self.dir / f"{role}.env"
        env_file.touch(mode=0o600)
        env_file.write_text("".join(f"{k}={v}\n" for k, v in env.items()))
        mcp = self.dir / f"mcp-{role}.json"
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

    def agent(self, phase: str, role: str, prompt: str) -> dict:
        """Run one headless Claude Code session with only the Heretto tools."""
        if role == "reviewer":
            account, token, extra = *self.reviewer, {}
        else:
            account, token = self.config.account, self.config.api_token
            extra = {
                "HERETTO_UPLOAD_DIRS": str(self.dir / "attachments"),
                "HERETTO_PUBLISH_SCENARIOS": PDF_SCENARIO,
            }
        mcp = self._server_config(role, account, token, extra)
        workdir = self.dir / f"cwd-{phase}"
        workdir.mkdir()
        command = [
            shutil.which("claude"),
            "-p",
            prompt,
            "--mcp-config",
            str(mcp),
            "--strict-mcp-config",
            "--allowedTools",
            "mcp__heretto-ccms",
            "--output-format",
            "json",
            "--max-turns",
            MAX_TURNS,
        ]
        if os.environ.get("HERETTO_E2E_MODEL"):
            command += ["--model", os.environ["HERETTO_E2E_MODEL"]]
        started = time.time()
        done = subprocess.run(
            command, cwd=workdir, capture_output=True, text=True, timeout=PHASE_TIMEOUT
        )
        (self.dir / f"{phase}.json").write_text(done.stdout)
        (self.dir / f"{phase}.stderr").write_text(done.stderr)
        try:
            result = json.loads(done.stdout)
        except json.JSONDecodeError:
            result = {"result": done.stdout[-2000:], "is_error": True}
        self.log.append(
            {
                "phase": phase,
                "minutes": round((time.time() - started) / 60, 1),
                "cost_usd": result.get("total_cost_usd"),
                "turns": result.get("num_turns"),
                "error": result.get("is_error"),
            }
        )
        return result

    def _create_file(self, folder_id: str, name: str, content: bytes, mime: str) -> str:
        response = self.http.post(
            f"{self.base_url}/rest/all-files/{folder_id}",
            content=f"<resource><name>{name}</name><mime-type>{mime}</mime-type></resource>",
            headers={"Content-Type": "application/xml"},
        )
        response.raise_for_status()
        doc_id = re.search(r'id="([^"]+)"', response.text).group(1)
        self.http.put(
            f"{self.base_url}/rest/all-files/{doc_id}/content",
            content=content,
            headers={"Content-Type": mime},
        ).raise_for_status()
        return doc_id

    def seed(self, files: dict[str, bytes], images: list[Path]) -> None:
        """Put an existing guide in the run folder, as a writer would find it."""
        image_folder = self._create_folder(self.folder_id, "images")
        for path in images:
            self._create_file(image_folder, path.name, path.read_bytes(), "image/png")
        for name, content in sorted(files.items()):
            self._create_file(self.folder_id, name, content, "application/xml")

    # Reading the delivered content

    def _children(self, folder_id: str) -> list[tuple[str, str, str]]:
        """(kind, name, id) for each item in a folder."""
        response = self.http.get(f"{self.config.base_url}/rest/all-files/{folder_id}")
        response.raise_for_status()
        children = ET.fromstring(response.text).find("children")
        return [
            (child.tag, child.get("name") or child.findtext("name"), child.get("id"))
            for child in (children if children is not None else [])
        ]

    def delivered(self) -> tuple[dict[str, bytes], list[str], dict[str, str]]:
        files, images, ids = {}, [], {}
        for kind, name, id_ in self._children(self.folder_id):
            if kind == "folder" and name == "images":
                images = sorted(n for _, n, _ in self._children(id_))
            elif kind == "resource" and name.endswith((".dita", ".ditamap")):
                ids[name] = id_
                files[name] = self.http.get(
                    f"{self.config.base_url}/rest/all-files/{id_}/content"
                ).content
        return files, images, ids

    def plant_defect(self) -> bool:
        """Break a style rule the reviewer must catch: a banned word in the
        first step of the installing task."""
        _, _, ids = self.delivered()
        doc_id = ids.get("t-installing-the-meter.dita")
        if not doc_id:
            return False
        url = f"{self.config.base_url}/rest/all-files/{doc_id}/content"
        content = self.http.get(url).text
        planted, count = re.subn(
            r"(<cmd\b[^>]*>)\s*([A-Z])",
            lambda m: m.group(1) + PLANTED + m.group(2).lower(),
            content,
            count=1,
        )
        if not count:
            return False
        self.http.put(
            url, content=planted.encode(), headers={"Content-Type": "application/xml"}
        ).raise_for_status()
        return True

    def publishes(self, map_id: str) -> list[dict]:
        response = self.http.get(
            f"{self.config.base_url}/ezdnxtgen/api/v2/files/{map_id}/publishes",
            headers={"Accept": "application/json"},
        )
        return response.json().get("content", []) if response.status_code == 200 else []


@pytest.fixture
def run(request):
    config, reason = load_config()
    if config is None:
        pytest.skip(reason)
    reviewer = _reviewer()
    if reviewer is None:
        pytest.skip(
            "HERETTO_TEST_REVIEWER_ACCOUNT / HERETTO_TEST_REVIEWER_TOKEN not set"
        )
    if not shutil.which("claude"):
        pytest.skip("the Claude Code CLI (claude) isn't on PATH")
    pytest.importorskip("PIL")
    scenario = Run(config, reviewer, getattr(request, "param", write_attachments))
    yield scenario
    scenario.http.close()


def _review_fix_and_grade(run, ticket, author, grade):
    """Plant a defect, review, fix and publish, then grade the result."""
    planted = run.plant_defect()
    reviewer = run.agent(
        "2-review",
        "reviewer",
        prompts.REVIEWER.format(folder_id=run.folder_id, ticket=ticket),
    )
    # What the reviewer raised, before the author resolves it.
    reviewed, _, _ = run.delivered()
    raised = [
        {"file": name, "kind": "draft comment", "text": c["text"]}
        for name, content in reviewed.items()
        for c in draft_comments(content)
        if c["author"] == run.reviewer[0]
    ] + [
        {"file": name, "kind": r["type"], "text": r["text"]}
        for name, content in reviewed.items()
        for r in reviews(content)
        if r["author"] == run.reviewer[0]
    ]
    fixer = run.agent("3-fix", "author", prompts.FIX.format(folder_id=run.folder_id))

    # Sessions that ended in an error (e.g. lost network) aren't the agents'
    # fault; report them separately so they're not mistaken for content issues.
    infrastructure = [
        f"[INFRA] {phase}: {result.get('result', '')[-200:]}"
        for phase, result in (
            ("1-author", author),
            ("2-review", reviewer),
            ("3-fix", fixer),
        )
        if result.get("is_error")
    ]
    try:
        files, images, ids = run.delivered()
    except httpx.HTTPError as e:
        report = {
            "run": run.name,
            "phases": run.log,
            "problems": infrastructure + [f"[INFRA] reading results: {e!r}"],
        }
        (run.dir / "report.json").write_text(json.dumps(report, indent=2))
        pytest.fail("\n".join(report["problems"]))
    problems = infrastructure + [str(p) for p in grade(files, images or [])]
    comments = [
        (name, c) for name, content in files.items() for c in draft_comments(content)
    ]
    if not raised:
        problems.append("[REVIEW] the reviewer raised nothing")
    caught = any(
        item["file"] == "t-installing-the-meter.dita"
        and (
            "GEN-BANNED-WORDS" in item["text"]
            or (item["kind"] == "deletion" and PLANTED.strip() in item["text"])
        )
        for item in raised
    )
    if planted and not caught:
        problems.append("[REVIEW] the reviewer missed the planted banned word")
    jobs = run.publishes(ids[MAP]) if MAP in ids else []
    if not any((j.get("status") or {}).get("result") == "SUCCESS" for j in jobs):
        problems.append("[PUBLISH] no successful publish of the map")

    report = {
        "run": run.name,
        "folder_id": run.folder_id,
        "planted_defect": planted,
        "phases": run.log,
        "agent_summaries": {
            "author": author.get("result", "")[-3000:],
            "reviewer": reviewer.get("result", "")[-3000:],
            "fix": fixer.get("result", "")[-3000:],
        },
        "files": sorted(files),
        "images": images,
        "raised_by_reviewer": raised,
        "draft_comments": [{"file": n, **c} for n, c in comments],
        "publishes": [
            {"job": j.get("jobId"), "result": (j.get("status") or {}).get("result")}
            for j in jobs
        ],
        "problems": problems,
    }
    (run.dir / "report.json").write_text(json.dumps(report, indent=2))
    assert (
        not problems
    ), f"{len(problems)} problems (see {run.dir}/report.json):\n" + "\n".join(problems)


def test_ticket_to_reviewed_published_map(run):
    attachments = "\n".join(f"- {p}" for p in run.attachments)
    author = run.agent(
        "1-author",
        "author",
        prompts.AUTHOR.format(
            folder_id=run.folder_id, attachments=attachments, ticket=TICKET
        ),
    )
    _review_fix_and_grade(run, TICKET, author, check)


@pytest.mark.parametrize("run", [write_alarm_attachment], indirect=True)
def test_feature_update_to_an_existing_guide(run):
    golden = {p.name: p.read_bytes() for p in GOLDEN.iterdir() if p.is_file()}
    run.seed(seeded_files(golden), write_attachments(run.dir / "existing-images"))
    attachments = "\n".join(f"- {p}" for p in run.attachments)
    author = run.agent(
        "1-author",
        "author",
        prompts.UPDATE_AUTHOR.format(
            folder_id=run.folder_id, attachments=attachments, ticket=ALARM_TICKET
        ),
    )
    _review_fix_and_grade(run, ALARM_TICKET, author, check_update)
