"""User stories with real agents on the end-to-end corpus.

    pytest -m agent_e2e tests/agent_e2e/test_stories.py               # every story
    pytest -m agent_e2e tests/agent_e2e/test_stories.py -k s13        # one story
    HERETTO_E2E_STORIES=smoke pytest -m agent_e2e tests/agent_e2e/test_stories.py

Each story loads fresh copies of the corpus (tests/e2e_corpus) into the test
branches, runs one headless Claude Code session with only the Heretto tools,
and grades the result. Reports go to .agent-e2e-runs/<story>-<time>/report.json.
Needs the integration settings and the claude CLI. See stories/README.md.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
import shutil

import pytest

from ..integration.harness import LOCKOUT_ADVICE, check_account, load_config
from .stories import harness
from .stories.colleague import reviewer_credentials

pytestmark = pytest.mark.agent_e2e


@pytest.fixture(scope="session")
def accounts_ok():
    """Both accounts can sign in, checked once before any story loads."""
    config, reason = load_config()
    if config is None:
        pytest.skip(reason)
    check_account(config.base_url, config.account, config.api_token, "test")
    account, token = reviewer_credentials()
    check_account(config.base_url, account, token, "reviewer")


SMOKE = {
    "s01-spec-change",
    "s06-warning-wording",
    "s13-wrong-branch",
    "s19-contradictions",
}


def _stories():
    from . import stories

    found = []
    for module in pkgutil.iter_modules(stories.__path__):
        if module.name.startswith("s") and module.name[1:3].isdigit():
            found.append(
                importlib.import_module(f"{stories.__name__}.{module.name}").STORY
            )
    found.sort(key=lambda s: s.id)
    if os.environ.get("HERETTO_E2E_STORIES") == "smoke":
        found = [s for s in found if s.id in SMOKE]
    return found


@pytest.mark.parametrize("story", _stories(), ids=lambda s: s.id)
def test_story(story, accounts_ok):
    if not shutil.which("claude"):
        pytest.skip("the claude CLI isn't on PATH")
    try:
        report = harness.run_story(story)
    except Exception as e:  # noqa: BLE001 - only 401s are handled here
        if "401" in str(e):
            # Don't move on to the next story: each would add a bad sign-in.
            pytest.exit(LOCKOUT_ADVICE.format(who="test or reviewer"), returncode=2)
        raise
    assert report["passed"], "\n".join(report["problems"])
