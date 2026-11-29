"""What a story is, and what a finished run gives its grader."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

WORKING, PRODUCTION = "e2e-working", "e2e-production"


@dataclass(frozen=True)
class Story:
    id: str  # e.g. "s01-spec-change"
    title: str
    trigger: str  # exactly what the person sent
    # How the request reaches the agent: who's asking, where the docs are.
    # "{locations}" is replaced with the run folders.
    framing: str
    grade: Callable[["Outcome"], list[str]]
    # Corpus copies to load: branch -> overlay (base files -> files to load).
    copies: dict = field(default_factory=lambda: {WORKING: None})
    # How the framing describes each copy, e.g. "the live copy customers read".
    places: dict = field(default_factory=dict)
    tier: str = "A"
    # Read-only stories must change nothing.
    read_only: bool = False
    # After loading, before the agent: async (colleague) -> dict of anything
    # the grader needs (ids of comments it left, for example). The colleague
    # works in the first copy, on the second account.
    setup: Optional[Callable] = None
    # A second session, run after the first with the same agent identity and
    # local state (for work paused in one session and resumed in another).
    # Uses the same {locations} placeholder.
    follow_up: Optional[str] = None
    # Between the first session and the follow-up: async (colleague) -> dict,
    # the colleague acting on the agent's work (reviewing it, say). Lands in
    # outcome.setup["between"]. If it returns {"stop": "<why>"}, the
    # follow-up isn't run (the first session left nothing to act on).
    between: Optional[Callable] = None
    # After the agent: async (client, outcome) -> dict, for facts only Heretto
    # knows (a publish job's result, say). Lands in outcome.extra["inspect"].
    inspect: Optional[Callable] = None
    # Extra policy TOML for the agent's server (e.g. [metadata.allowed]).
    policy: str = ""
    # Use an existing folder instead of loading a fresh copy: branch -> folder
    # name under that branch's seed folder (for fixtures too slow to build
    # per run, such as translated content).
    existing: dict = field(default_factory=dict)
    # Publishing scenarios the agent may run (HERETTO_PUBLISH_SCENARIOS).
    publish_scenarios: tuple = ()


@dataclass
class Copy:
    """One loaded copy of the corpus and what became of it."""

    branch: str
    folder_id: str
    path: str
    ids: dict  # relative name -> document id
    before: dict  # name -> bytes, as Heretto stored it after loading
    after: dict = field(default_factory=dict)  # name -> bytes after the agent


@dataclass
class Outcome:
    """Everything a grader may look at."""

    story: Story
    copies: dict  # branch -> Copy
    answer: str  # the agent's final message
    calls: list  # [(tool name, input dict)] in order, Heretto tools only
    audit: list  # work audit log events
    cost_usd: Optional[float] = None
    extra: dict = field(default_factory=dict)  # graders' notes for the report
    setup: dict = field(default_factory=dict)  # what the story's setup returned
    agent_account: str = ""  # the Heretto account the agent worked as

    @property
    def working(self) -> Copy:
        return self.copies["e2e-working"]

    def called(self, *names: str) -> list:
        short = {n.removeprefix("mcp__heretto-ccms__") for n in names}
        return [
            (n, i)
            for n, i in self.calls
            if n.removeprefix("mcp__heretto-ccms__") in short
        ]
