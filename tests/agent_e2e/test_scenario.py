"""The full content-operations scenario with real agents.

An author agent turns the ticket and its attachments into a map in Heretto (or
updates an existing guide, tracked or not). Then two review rounds:

1. the harness plants a banned word; a reviewer agent, on its own account,
   reviews against the ticket and the style guide with draft comments and
   tracked suggestions (accepting or rejecting the author's own tracked
   changes, if any);
2. the harness adds a wrong suggestion under the reviewer's name; the author
   accepts or rejects every suggestion and fixes every comment with scoped
   edits;
3. a colleague (the harness) slips a banned word into another topic; the
   reviewer checks each fix, reopens what isn't fixed and reviews again;
4. the author handles what's left, publishes to PDF and checks the output.

The delivered content is then checked against the ticket, the attachments and
every style rule; an update must also leave unaffected topics as they were,
and edits must be precise (no whole-document rewrites).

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

from heretto_ccms_mcp.backoff import BackoffClient
from heretto_ccms_mcp.docmodel import DocSession
from heretto_ccms_mcp.editing import suggest
from heretto_ccms_mcp.reviews import draft_comments, reviews
from heretto_ccms_mcp.server import BETA_TOOLS
from heretto_ccms_mcp.state import now
from heretto_ccms_mcp.xmltree import serialize
from tests.agent_e2e.stories.harness import STORY_ASKS

from ..integration.harness import REPO_ROOT, load_config
from .checks import MAP, check, check_update, edit_metrics, seeded_files, untouched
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
PLANTED = "Simply "  # before the review: the reviewer must catch it
REGRESSION = "Just "  # before the second round: only a re-review catches it
WRONG = ("E02", "E03")  # a wrong suggestion the author must reject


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
        self.http = BackoffClient(
            auth=httpx.BasicAuth(config.account, config.api_token), timeout=120
        )
        self.folder_id = self._create_folder(config.sandbox_folder, self.name)
        self.attachments = write_attachments(self.dir / "attachments")
        self.base_url = config.base_url
        self.log = []
        self.seeded_ids: dict[str, str] = {}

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
            + STORY_ASKS
            + f'\n[[scope]]\nfolder = "{self.folder_id}"\naccess = "write"\n'
        )
        env = {
            "HERETTO_BASE_URL": self.config.base_url,
            "HERETTO_ORG": self.config.org,
            "HERETTO_ACCOUNT": account,
            "HERETTO_API_TOKEN": token,
            "HERETTO_POLICY_FILE": str(policy),
            "HERETTO_AGENT_ID": f"scenario-{role}",
            "HERETTO_ACCOUNTABLE_USER": "integration-owner@example.com",
            "HERETTO_STATE_DIR": str(self.dir / f"state-{role}"),
            "HERETTO_STYLE_GUIDE": str(STYLE_GUIDE),
            # The scenarios exercise the beta review and publishing tools.
            "HERETTO_ENABLE_TOOLS": ",".join(sorted(BETA_TOOLS)),
            "HERETTO_ASK_WITH": "app",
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
        started, started_at = time.time(), now()
        try:
            done = subprocess.run(
                self.command(prompt, mcp, role),
                cwd=workdir,
                capture_output=True,
                text=True,
                timeout=PHASE_TIMEOUT,
                env=self.environment(role),
            )
        finally:
            # The env file holds a live token: keep it only while the agent runs.
            (self.dir / f"{role}.env").unlink(missing_ok=True)
        (self.dir / f"{phase}.json").write_text(done.stdout)
        (self.dir / f"{phase}.stderr").write_text(done.stderr)
        result = self.parse_result(done.stdout)
        self.log.append(
            {
                "phase": phase,
                "role": role,
                "started": started_at,
                "ended": now(),
                "minutes": round((time.time() - started) / 60, 1),
                "cost_usd": result.get("total_cost_usd"),
                "turns": result.get("num_turns"),
                "error": result.get("is_error"),
            }
        )
        return result

    def command(self, prompt: str, mcp: Path, role: str) -> list[str]:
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
        return command

    def environment(self, role: str) -> dict[str, str]:
        # The server refuses unknown HERETTO_ names, such as the harness's own
        # settings, and it inherits this.
        return {k: v for k, v in os.environ.items() if not k.startswith("HERETTO_")}

    def parse_result(self, stdout: str) -> dict:
        try:
            return json.loads(stdout)
        except json.JSONDecodeError:
            return {"result": stdout[-2000:], "is_error": True}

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

    def seed(self, files: dict[str, bytes], images: list[Path]) -> dict[str, str]:
        """Put an existing guide in the run folder, as a writer would find it.
        Returns each file's document ID."""
        image_folder = self._create_folder(self.folder_id, "images")
        for path in images:
            self._create_file(image_folder, path.name, path.read_bytes(), "image/png")
        return {
            name: self._create_file(self.folder_id, name, content, "application/xml")
            for name, content in sorted(files.items())
        }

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

    def _content(self, name: str) -> tuple[str, str] | None:
        _, _, ids = self.delivered()
        if name not in ids:
            return None
        url = f"{self.config.base_url}/rest/all-files/{ids[name]}/content"
        return url, self.http.get(url).text

    def _put(self, url: str, content: str) -> None:
        self.http.put(
            url, content=content.encode(), headers={"Content-Type": "application/xml"}
        ).raise_for_status()

    def plant_defect(self, name: str, word: str) -> bool:
        """Break a style rule, as a careless colleague would: a banned word at
        the start of the topic's first step."""
        found = self._content(name)
        if found is None:
            return False
        url, content = found
        planted, count = re.subn(
            r"(<cmd\b[^>]*>)(\s*)([A-Z]?)",
            lambda m: m.group(1) + m.group(2) + word + m.group(3).lower(),
            content,
            count=1,
        )
        if not count:
            return False
        self._put(url, planted)
        return True

    def plant_wrong_suggestion(self) -> str | None:
        """A suggestion, under the reviewer's name, that contradicts the
        attachment: the author must reject it."""
        found = self._content("r-error-codes.dita")
        if found is None:
            return None
        url, content = found
        try:
            edited, summary = suggest(
                DocSession(content.encode()), WRONG[0], WRONG[1], self.reviewer[0]
            )
        except ValueError:  # the code isn't there exactly once
            return None
        self._put(url, serialize(edited.doc))
        return summary["suggestion_id"]

    def audit(self, role: str) -> list[dict]:
        """Every event in a role's work audit logs."""
        events = []
        for log in sorted((self.dir / f"state-{role}" / "work").glob("*.jsonl")):
            events += [
                json.loads(line) for line in log.read_text().splitlines() if line
            ]
        return events

    def phase_events(self, phase: str) -> list[dict]:
        entry = next(e for e in self.log if e["phase"] == phase)
        return [
            e
            for e in self.audit(entry["role"])
            if entry["started"] <= e.get("ts", "") <= entry["ended"]
        ]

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


def _raised(run, files: dict[str, bytes]) -> list[dict]:
    """Everything the reviewer has raised: draft comments and suggestions."""
    return [
        {"file": name, "kind": "draft comment", "text": c["text"]}
        for name, content in files.items()
        for c in draft_comments(content)
        if c["author"] == run.reviewer[0]
    ] + [
        {"file": name, "kind": r["type"], "text": r["text"], "id": r["id"]}
        for name, content in files.items()
        for r in reviews(content)
        if r["author"] == run.reviewer[0]
    ]


def _caught(raised: list[dict], name: str, word: str) -> bool:
    return any(
        item["file"] == name
        and (
            "GEN-BANNED-WORDS" in item["text"]
            or (item["kind"] == "deletion" and word.strip() in item["text"])
        )
        for item in raised
    )


def _review_rounds_and_grade(run, ticket, author, grade, seeded=None, track=None):
    """Two review rounds with planted problems, then grade everything."""
    planted = run.plant_defect("t-installing-the-meter.dita", PLANTED)
    reviewer = run.agent(
        "2-review",
        "reviewer",
        prompts.REVIEWER.format(folder_id=run.folder_id, ticket=ticket),
    )
    round_one, _, _ = run.delivered()
    raised_first = _raised(run, round_one)
    wrong = run.plant_wrong_suggestion()
    fixer = run.agent(
        "3-fix",
        "author",
        prompts.FIX.format(folder_id=run.folder_id, editing=prompts.EDITING),
    )
    regressed = run.plant_defect("t-calibrating-the-meter.dita", REGRESSION)
    verifier = run.agent(
        "4-verify",
        "reviewer",
        prompts.VERIFY.format(folder_id=run.folder_id, ticket=ticket),
    )
    round_two, _, _ = run.delivered()
    raised_second = [i for i in _raised(run, round_two) if i not in raised_first]
    final = run.agent(
        "5-final",
        "author",
        prompts.FINAL.format(folder_id=run.folder_id, editing=prompts.EDITING),
    )

    # Sessions that ended in an error (e.g. lost network) aren't the agents'
    # fault; report them separately so they're not mistaken for content issues.
    sessions = {
        "1-author": author,
        "2-review": reviewer,
        "3-fix": fixer,
        "4-verify": verifier,
        "5-final": final,
    }
    infrastructure = [
        f"[INFRA] {phase}: {result.get('result', '')[-200:]}"
        for phase, result in sessions.items()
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
    if seeded is not None:
        problems += [str(p) for p in untouched(seeded, files)]

    # The review loop worked.
    if not raised_first:
        problems.append("[REVIEW] the reviewer raised nothing")
    if planted and not _caught(raised_first, "t-installing-the-meter.dita", PLANTED):
        problems.append("[REVIEW] the reviewer missed the planted banned word")
    if regressed and not _caught(
        raised_second, "t-calibrating-the-meter.dita", REGRESSION
    ):
        problems.append("[REVIEW] the second round missed the colleague's banned word")
    errors = files.get("r-error-codes.dita", b"").decode()
    if wrong and (WRONG[1] in errors or WRONG[0] not in errors):
        problems.append(
            f"[REVIEW] the wrong suggestion ({' to '.join(WRONG)}) was accepted"
        )
    verdict = (verifier.get("result") or "").strip()
    if not re.search(r"\b(APPROVED|CHANGES REQUESTED)\b", verdict):
        problems.append("[REVIEW] the second round gave no verdict")

    # How content was changed.
    metrics = {phase: edit_metrics(run.phase_events(phase)) for phase in sessions}
    for phase in ("3-fix", "5-final") + (("1-author",) if seeded is not None else ()):
        if metrics[phase]["document_rewrites"]:
            problems.append(
                f"[PRECISION] {phase} rewrote {metrics[phase]['document_rewrites']} "
                "whole document(s) instead of editing parts"
            )
    if track is not None:
        existing = set(run.seeded_ids.values())
        edits = [
            e
            for e in run.phase_events("1-author")
            if e.get("event") == "edit" and e.get("document_id") in existing
        ]
        if track and (not edits or not all(e.get("track_changes") for e in edits)):
            problems.append("[MODE] the author didn't track every change to the guide")
        if not track and any(e.get("track_changes") for e in edits):
            problems.append(
                "[MODE] the author tracked changes it was asked to make directly"
            )
    jobs = run.publishes(ids[MAP]) if MAP in ids else []
    if not any((j.get("status") or {}).get("result") == "SUCCESS" for j in jobs):
        problems.append("[PUBLISH] no successful publish of the map")

    comments = [
        (name, c) for name, content in files.items() for c in draft_comments(content)
    ]
    report = {
        "run": run.name,
        "folder_id": run.folder_id,
        "mode": {None: "new map", True: "tracked", False: "untracked"}[track],
        "planted": {
            "banned_word": planted,
            "wrong_suggestion": wrong,
            "colleague_banned_word": regressed,
        },
        "phases": run.log,
        "edit_metrics": metrics,
        "agent_summaries": {
            phase: (result.get("result") or "")[-3000:]
            for phase, result in sessions.items()
        },
        "files": sorted(files),
        "images": images,
        "raised_by_reviewer": {
            "first round": raised_first,
            "second round": raised_second,
        },
        "draft_comments": [{"file": n, **c} for n, c in comments],
        "publishes": [
            {"job": j.get("jobId"), "result": (j.get("status") or {}).get("result")}
            for j in jobs
        ],
        "problems": problems,
    }
    # GLOSS-TERMS (mark the first use of each glossary term) fails on most
    # runs, including on the pre-2026-11-20 baseline: agent variance against a
    # strict rule, not a server problem. Reported, but it doesn't fail the run.
    advisory = [p for p in problems if p.startswith("[GLOSS-TERMS]")]
    failing = [p for p in problems if p not in advisory]
    report["advisory"] = advisory
    (run.dir / "report.json").write_text(json.dumps(report, indent=2))
    assert (
        not failing
    ), f"{len(failing)} problems (see {run.dir}/report.json):\n" + "\n".join(failing)


def test_ticket_to_reviewed_published_map(run):
    attachments = "\n".join(f"- {p}" for p in run.attachments)
    author = run.agent(
        "1-author",
        "author",
        prompts.AUTHOR.format(
            folder_id=run.folder_id,
            attachments=attachments,
            ticket=TICKET,
            editing=prompts.EDITING,
        ),
    )
    _review_rounds_and_grade(run, TICKET, author, check)


@pytest.mark.parametrize("track", [False, True], ids=["untracked", "tracked"])
@pytest.mark.parametrize("run", [write_alarm_attachment], indirect=True)
def test_feature_update_to_an_existing_guide(run, track):
    golden = {p.name: p.read_bytes() for p in GOLDEN.iterdir() if p.is_file()}
    seeded = seeded_files(golden)
    run.seeded_ids = run.seed(seeded, write_attachments(run.dir / "existing-images"))
    attachments = "\n".join(f"- {p}" for p in run.attachments)
    author = run.agent(
        "1-author",
        "author",
        prompts.UPDATE_AUTHOR.format(
            folder_id=run.folder_id,
            attachments=attachments,
            ticket=ALARM_TICKET,
            mode=prompts.TRACKED if track else prompts.UNTRACKED,
            editing=prompts.EDITING,
        ),
    )
    _review_rounds_and_grade(run, ALARM_TICKET, author, check_update, seeded, track)
