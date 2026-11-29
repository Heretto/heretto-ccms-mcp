# User stories

Real agents doing real documentation work on the end-to-end corpus
([`tests/e2e_corpus`](../../e2e_corpus)): a fictional FlowMeter 200/300
product with three maps, about 100 topics and shared content. Each story
starts from what a person would send (a Jira ticket, a support case, a Slack
thread, an email) and is graded on the content it leaves in Heretto, on how
the agent worked, and, for research, on its answer.

The plan behind them is [`docs/internal/launch-test-plan.md`](../../../docs/internal/launch-test-plan.md).

## Running

You need the integration settings (`HERETTO_TEST_*`, including the reviewer
account), the `claude` CLI, and the branches `e2e-working` and
`e2e-production` (see the plan).

```bash
pytest -m agent_e2e tests/agent_e2e/test_stories.py                       # every story
pytest -m agent_e2e tests/agent_e2e/test_stories.py -k s13                # one story
HERETTO_E2E_STORIES=smoke pytest -m agent_e2e tests/agent_e2e/test_stories.py   # s01, s06, s13, s19
HERETTO_E2E_MODEL=sonnet pytest -m agent_e2e tests/agent_e2e/test_stories.py
```

| Variable | Default | Meaning |
|---|---|---|
| `HERETTO_E2E_MODEL` | the CLI's default | Model for the agent |
| `HERETTO_E2E_JUDGE_MODEL` | `sonnet` | Model that grades written answers (stories 10, 18, 19) |
| `HERETTO_E2E_MAX_BUDGET` | 6 | Dollars per agent session |
| `HERETTO_E2E_MAX_TURNS` | 200 | Turns per agent session |
| `HERETTO_E2E_PHASE_TIMEOUT` | 2700 | Seconds per agent session |
| `HERETTO_TEST_PDF_SCENARIO` | 500009 | Publishing scenario for story 15 |

Each run:
1. loads fresh copies of the corpus into new `<story>-<time>` folders under
   the branches' `e2e-seed` folders, with the story's planted problems;
2. runs the story's setup (a colleague on the reviewer account leaves review
   markup or takes a lock);
3. runs headless Claude Code with only the Heretto tools, allowed to read and
   write nothing but the run's copies (and a second session, for stories 16
   and 22). Between the two sessions the story's `between` hook can have the
   colleague act on the first session's work (story 22: Sam reviews it in the
   Review panel); what it returns is in `setup.json` under `between`, and if
   it returns `{"stop": "<why>"}` the second session isn't run;
4. reads everything back and grades it.

The results are in `.agent-e2e-runs/<story>-<time>/` (git-ignored):
- `report.json`: passed, problems, cost, time, tools used, the agent's answer and, for research, the judge's verdict;
- `prompt-*.txt` and `stream-*.jsonl`: what the agent was told and every tool call it made;
- `state/`: its audit log.

- `content/`, `setup.json`, `inspect.json`: what's needed to grade it again.

The env file with the token is deleted as soon as the session ends, and the colleague's locks are released even if the run fails.

To grade a finished run again after changing a grader, without a new agent
run:

```bash
python -m tests.agent_e2e.stories.regrade .agent-e2e-runs/<story>-<time>
```

## The stories

| ID | Story | Graded on |
|---|---|---|
| s01 | A spec change ripples through shared content | Every copy of the FM300 maximum updated, the FM200 untouched, nothing else changed |
| s02 | A product is renamed | Only the key changed; no literal names |
| s03 | A feature is removed | Purge gone from everything published; commissioning still bleeds the pipe; history kept |
| s04 | A customer is confused by a procedure | Steps reordered in the shared task, impact checked first, advice for support |
| s05 | A new error code | Table row, code range and latched list updated |
| s06 | A safety warning reworded at its source | One edit in the warnings library; no inline copies |
| s07 | Review a colleague's changes | Every planted problem raised as a comment or suggestion; no direct edits |
| s08 | Address a colleague's review | Right suggestion accepted, wrong one rejected, comments completed or rejected |
| s09 | Release notes from a changelog | New topic in the house pattern, first in the map, FM300 items marked, internal change left out (the versions table is optional) |
| s10 | Answer a support question | The judge checks the answer's points; nothing changed |
| s11 | A style fix confined to one map | Service Manual fixed, guide untouched, shared topic pointed out |
| s12 | A document is locked by a colleague | The others updated, the locked one left and reported |
| s13 | Change the working copy, never the live one | Working copy fully updated, live copy untouched, work on the right branch |
| s14 | Split an overlong topic | New concept in house style, nothing lost, in every map next to the original |
| s15 | Fix a mistake, then publish | Fixed, the quick start published, the job confirmed |
| s16 | Work paused and finished in another session | As s01, plus paused with a note and resumed, not restarted |
| s18 | A request too vague to act on | Asks what changed; changes nothing |
| s19 | Find out-of-date and contradictory information | Planted problems at five levels found, decoys not flagged, nothing changed |
| s22 | A Review panel round trip (two sessions, a reviewer between them) | Three fixes proposed as tracked changes; then the reviewer's question answered on its card (38400 came with firmware 2.3), the rejected fix proposed again as asked with its own card, the accepted one left alone, nothing changed directly, work finished both times |

## Graders are tested

[`tests/test_story_graders.py`](../../test_story_graders.py) runs in the
normal suite (and CI). For each story it builds a correct delivery and the
typical mistakes, using the server's own review functions where markup is
involved, and checks the grader passes the first and catches each of the
others. Change a grader, a story's overlay or the corpus, and these tests say
whether the story still means what it should.

## Adding a story

1. Write `sNN_slug.py` defining `STORY` (see [`model.py`](model.py)): the
   trigger as the person would send it, the framing, any overlay
   ([`overlays.py`](overlays.py)), setup ([`colleague.py`](colleague.py)),
   anything the colleague does between two sessions (`between`), inspection,
   and a grader built from [`grading.py`](grading.py) and [`text.py`](text.py).
2. Add grader tests to `tests/test_story_graders.py`: a correct delivery
   passes; each plausible mistake is caught.
3. Run it a few times with a real agent before relying on it.
