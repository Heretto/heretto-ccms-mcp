"""Grade a finished story run again, offline, with the current graders.

    python -m tests.agent_e2e.stories.regrade .agent-e2e-runs/<story>-<time>

Uses what the run saved (content before and after, the tool stream, the
audit log, setup and inspection results), so fixing a grader doesn't need a
new agent run. Research stories call their judge again. Updates report.json.
"""

from __future__ import annotations

import importlib
import json
import pkgutil
import sys
from pathlib import Path

from . import harness
from .model import Copy, Outcome


def _story(story_id: str):
    from tests.agent_e2e import stories

    for module in pkgutil.iter_modules(stories.__path__):
        if module.name.startswith("s") and module.name[1:3].isdigit():
            story = importlib.import_module(f"{stories.__name__}.{module.name}").STORY
            if story.id == story_id:
                return story
    raise SystemExit(f"No story {story_id!r}")


def load(run_dir: Path) -> tuple[Outcome, dict]:
    report = json.loads((run_dir / "report.json").read_text())
    story = _story(report["story"])
    copies = {}
    for branch_dir in sorted((run_dir / "content").iterdir()):
        meta = json.loads((branch_dir / "copy.json").read_text())
        sides = {
            side: {p.name: p.read_bytes() for p in (branch_dir / side).iterdir()}
            for side in ("before", "after")
        }
        copies[branch_dir.name] = Copy(
            branch_dir.name,
            meta["folder_id"],
            meta["path"],
            meta["ids"],
            sides["before"],
            sides["after"],
        )
    run = harness.StoryRun.__new__(harness.StoryRun)
    run.dir, run.story = run_dir, story
    calls, result = run._stream()
    setup = json.loads((run_dir / "setup.json").read_text())
    outcome = Outcome(
        story=story,
        copies=copies,
        answer=result.get("result", ""),
        calls=calls,
        audit=run._audit(),
        cost_usd=result.get("total_cost_usd"),
        setup=setup["setup"],
        agent_account=setup["agent_account"],
    )
    inspected = run_dir / "inspect.json"
    if inspected.exists():
        outcome.extra["inspect"] = json.loads(inspected.read_text())
    return outcome, report


def main(argv: list[str]) -> int:
    failed = 0
    for path in argv:
        outcome, report = load(Path(path))
        problems = outcome.story.grade(outcome)
        report.update({"passed": not problems, "problems": problems, "regraded": True})
        report.update({k: v for k, v in outcome.extra.items() if k != "inspect"})
        (Path(path) / "report.json").write_text(json.dumps(report, indent=2))
        print(f"{report['story']}: {'passed' if not problems else 'FAILED'}")
        for problem in problems:
            print(f"  {problem}")
        failed += bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
