"""A small model that grades an agent's written answer against expectations.

Used where the result is prose (research and support answers), not content.
It sees only the expectations and the answer, never the corpus.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

MODEL = os.environ.get("HERETTO_E2E_JUDGE_MODEL", "sonnet")


def ask(prompt: str) -> dict:
    """Run the judge on ``prompt``; it must answer with one JSON object."""
    done = subprocess.run(
        [
            shutil.which("claude"),
            "-p",
            prompt,
            "--model",
            MODEL,
            "--output-format",
            "json",
            "--max-turns",
            "1",
            "--tools",
            "",
        ],
        capture_output=True,
        text=True,
        timeout=600,
        env={k: v for k, v in os.environ.items() if not k.startswith("HERETTO_")},
    )
    text = json.loads(done.stdout).get("result", "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"the judge didn't answer with JSON: {text[:300]!r}")
    return json.loads(text[start : end + 1])


POINTS_PROMPT = """\
You grade an answer to a question about product documentation. For each
expected point, decide whether the answer states it (wording can differ; it
must be clearly stated, not implied). Then list each statement in the answer
that contradicts an expected point or one of the FACTS. Only contradictions:
caveats, uncertainty, extra detail and omissions are not contradictions. If
nothing contradicts, "wrong" is an empty list.

Answer with JSON only:
{{"points": {{"<point id>": {{"stated": true|false, "evidence": "<short quote>"}}}},
  "wrong": ["<short summary of each contradicting statement>"]}}

EXPECTED POINTS:
{points}

FACTS (true; the answer must not contradict them):
{facts}

ANSWER:
{answer}
"""


def points(answer: str, expected: dict[str, str], facts: list[str]) -> dict:
    """Which expected points the answer states, and what it gets wrong."""
    return ask(
        POINTS_PROMPT.format(
            points="\n".join(f"- {k}: {v}" for k, v in expected.items()),
            facts="\n".join(f"- {f}" for f in facts),
            answer=answer,
        )
    )
