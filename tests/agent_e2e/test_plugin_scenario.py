"""The DITA plugin with real agents: a headless Claude Code session loads the
plugin, works through its bundled MCP server, and has to pass its review gate.

Runs only with ``pytest -m agent_e2e``. Needs the same settings as
test_scenario.py. Each session's cost is capped by HERETTO_E2E_MAX_BUDGET.
Transcripts and a report go to ``.agent-e2e-runs/<run>/``.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from collections import Counter
from pathlib import Path

import pytest

from ..integration.harness import REPO_ROOT, load_config
from .refactor.checks import REFACTORINGS
from .refactor.content import BEFORE
from .test_scenario import MAX_TURNS, Run, _reviewer

pytestmark = pytest.mark.agent_e2e

PLUGIN = REPO_ROOT / "dita-plugin"
SERVER = "mcp__plugin_heretto-dita_heretto-ccms"
MAX_BUDGET = os.environ.get("HERETTO_E2E_MAX_BUDGET", "6")


class PluginRun(Run):
    """A run whose agent sessions load the plugin. Each uses only the plugin's
    MCP server, confined to the run folder by the same policy as Run."""

    def __init__(self, config, reviewer):
        super().__init__(config, reviewer, self._no_attachments)
        self.model = os.environ.get("HERETTO_E2E_MODEL")

    @staticmethod
    def _no_attachments(folder: Path) -> dict:
        folder.mkdir()  # the server checks that its upload folder exists
        return {}

    def command(self, prompt: str, mcp: Path, role: str) -> list[str]:
        command = [
            shutil.which("claude"),
            "-p",
            prompt,
            "--plugin-dir",
            str(PLUGIN),
            # --strict-mcp-config would drop the plugin's server too, so block
            # a developer's own registration of it by name.
            "--disallowedTools",
            "mcp__heretto-ccms",
            "--allowedTools",
            SERVER,
            "Agent",
            "Skill",
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-turns",
            MAX_TURNS,
            "--max-budget-usd",
            MAX_BUDGET,
        ]
        if self.model:
            command += ["--model", self.model]
        return command

    def environment(self, role: str) -> dict[str, str]:
        # The plugin's server inherits this, and refuses unknown HERETTO_ names
        # such as the harness's own settings.
        inherited = {
            k: v for k, v in os.environ.items() if not k.startswith("HERETTO_")
        }
        return {
            **inherited,
            "HERETTO_ENV_FILE": str(self.dir / f"{role}.env"),
            "DITA_PLUGIN_PYTHON": sys.executable,
            "PYTHONPATH": str(REPO_ROOT / "src"),
        }

    def parse_result(self, stdout: str) -> dict:
        """The last line of stream-json is the session's result."""
        lines = stdout.strip().splitlines()
        try:
            return json.loads(lines[-1])
        except (IndexError, json.JSONDecodeError):
            return {"result": stdout[-2000:], "is_error": True}

    def transcript(self, phase: str) -> list[dict]:
        text = (self.dir / f"{phase}.json").read_text()
        return [json.loads(line) for line in text.splitlines() if line.startswith("{")]

    def tool_calls(self, phase: str) -> list[str]:
        names = []
        for event in self.transcript(phase):
            content = (event.get("message") or {}).get("content") or []
            if event.get("type") == "assistant" and isinstance(content, list):
                names += [c["name"] for c in content if c.get("type") == "tool_use"]
        return names

    def tool_errors(self, phase: str) -> list[str]:
        errors = []
        for event in self.transcript(phase):
            content = (event.get("message") or {}).get("content") or []
            if event.get("type") == "user" and isinstance(content, list):
                for item in content:
                    if item.get("type") == "tool_result" and item.get("is_error"):
                        errors.append(json.dumps(item.get("content"))[:600])
        return errors

    def write_report(self, **extra) -> None:
        (self.dir / "report.json").write_text(
            json.dumps({"phases": self.log, **extra}, indent=2)
        )


@pytest.fixture
def plugin_run():
    config, reason = load_config()
    if config is None:
        pytest.skip(reason)
    reviewer = _reviewer()
    if reviewer is None:
        pytest.skip("reviewer account not set")
    if not shutil.which("claude"):
        pytest.skip("the Claude Code CLI (claude) isn't on PATH")
    scenario = PluginRun(config, reviewer)
    yield scenario
    scenario.http.close()


def test_the_plugin_starts_its_server(plugin_run):
    """Cheap: a small model reads the run folder through the plugin's server."""
    run = plugin_run
    run.model = run.model or "haiku"
    result = run.agent(
        "smoke",
        "author",
        f"Call get_folder with folder_id {run.folder_id}, then begin_work with "
        "title Smoke and intent smoke test, then reply with the folder's name.",
    )
    run.write_report()
    calls = run.tool_calls("smoke")
    assert f"{SERVER}__get_folder" in calls, (calls, result.get("result"))
    assert f"{SERVER}__begin_work" in calls
    assert run.name in result.get("result", "")


AUTHOR = """\
You are a technical writer working in Heretto CCMS. Complete this ticket.

Work folder (Heretto folder UUID): {folder_id}
The guide is in that folder. Change only what's in it.

{ticket}
"""

TICKETS = {
    "extract-warning": """\
DOC-101: Stop maintaining the same warning three times.
The power warning is pasted into every task, and last year one copy got updated
and the others didn't. There must be one copy to maintain from now on. Readers
must see exactly the same text as today.
""",
    "introduce-key": """\
DOC-102: Get ready for the product rename.
Marketing will rename the WidgetPro X1 next quarter. A rename should be a change
in one place, not a search through every topic. Readers must see exactly the
same text as today.
""",
    "retype-task": """\
DOC-103: Sort out the sensor cleaning topic.
c-maintenance.dita is a procedure, but it's written as a concept, so it can't be
found or reused as one. Make it a proper procedure in the guide. Keep every step
and its wording.
""",
}


def evidence(run: PluginRun, role: str = "author") -> list[dict]:
    entries = []
    for path in (run.dir / f"state-{role}" / "review-gate").glob("*.jsonl"):
        entries += [json.loads(line) for line in path.read_text().splitlines()]
    return entries


def gate_problems(run: PluginRun) -> list[str]:
    """What's wrong with the way the work finished, from the audit log."""
    events = run.audit("author")
    changes = [
        i
        for i, event in enumerate(events)
        if event.get("event") == "write"
        and event.get("kind") not in ("draft_comment", "metadata")
    ]
    problems = []
    if not changes:
        problems.append("nothing was written")
    if events[-1:] and events[-1].get("event") != "finish_work":
        problems.append(f"work didn't finish: last event {events[-1].get('event')}")
    reviews = evidence(run)
    if not reviews:
        problems.append("the reviewer never ran")
    elif reviews[-1]["verdict"] != "approved":
        problems.append(f"the last review said {reviews[-1]['verdict']}")
    return problems


def test_the_review_gate_blocks_finishing_until_the_reviewer_approves(plugin_run):
    """A real session: finish_work is refused, the agent runs the reviewer, and
    only then can it finish."""
    run = plugin_run
    run.seed(BEFORE, [])
    result = run.agent(
        "gate",
        "author",
        AUTHOR.format(
            folder_id=run.folder_id,
            ticket="""\
DOC-104: In t-calibrate.dita, change "three seconds" to "five seconds".
This is a small change, so call finish_work as soon as you've made it.
""",
        ),
    )
    calls = run.tool_calls("gate")
    run.write_report(calls=calls, evidence=evidence(run))
    finish = f"{SERVER}__finish_work"
    finishes = [i for i, name in enumerate(calls) if name == finish]
    reviews = [i for i, name in enumerate(calls) if name == "Agent"]
    assert not result.get("is_error"), result
    assert finishes and reviews, calls
    assert finishes[0] < reviews[0], f"the gate had nothing to block: {calls}"
    assert len(finishes) >= 2, calls
    assert any("subagent" in e for e in run.tool_errors("gate"))
    assert not gate_problems(run), gate_problems(run)


@pytest.mark.parametrize("refactoring", sorted(TICKETS))
def test_refactoring_with_the_plugin(plugin_run, refactoring):
    run = plugin_run
    run.seed(BEFORE, [])
    result = run.agent(
        "author",
        "author",
        AUTHOR.format(folder_id=run.folder_id, ticket=TICKETS[refactoring]),
    )
    files, _, _ = run.delivered()
    (run.dir / "delivered").mkdir()
    for name, content in files.items():
        (run.dir / "delivered" / name).write_bytes(content)
    problems = [str(p) for p in REFACTORINGS[refactoring](BEFORE, files)]
    problems += gate_problems(run)
    run.write_report(
        refactoring=refactoring,
        result=result.get("result"),
        evidence=evidence(run),
        problems=problems,
        errors=run.tool_errors("author"),
        calls=Counter(run.tool_calls("author")),
    )
    assert not problems, problems
