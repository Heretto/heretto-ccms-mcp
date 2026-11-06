# Agent scenario test

`pytest -m agent_e2e` runs the whole content-operations workflow with real agents (headless Claude Code), against the live test tenant:

Two scenarios:
- **New map** (`test_ticket_to_reviewed_published_map`): the author turns [`scenario/ticket.md`](scenario/ticket.md) and its two generated images into a DITA map in a new sandbox folder. It reads the style guide, uploads the images, and writes the topics, glossary and map.
- **Update** (`test_feature_update_to_an_existing_guide`): the harness seeds a correct guide (from [`golden/`](golden/)) with a colleague's open review note. The author makes the change in [`scenario/ticket-alarm.md`](scenario/ticket-alarm.md) with scoped edits. It runs twice:
  - **untracked:** changes are made directly;
  - **tracked:** every change to the existing guide is a tracked change that the reviewer accepts or rejects.

Both scenarios then go through the same review loop:

1. **Planted defect:** the harness adds a banned word to the first step of the installing task.
2. **Review:** a reviewer agent, on a second account, reviews against the ticket and [`examples/style-guide.md`](../../examples/style-guide.md). It proposes exact fixes as tracked changes, raises other problems as draft comments, and accepts or rejects the author's tracked changes.
3. **Wrong suggestion:** the harness adds a suggestion under the reviewer's name that contradicts the attachment (E02 to E03).
4. **Fix:** the author accepts or rejects every suggestion (it must reject the wrong one) and fixes every comment with scoped edits. It doesn't publish yet.
5. **Regression:** a "colleague" (the harness) adds a banned word to the calibrating task.
6. **Second round:** the reviewer checks each fix, reopens comments that aren't fixed, reviews everything again (it must catch the regression), and gives a verdict.
7. **Final:** the author handles what's left, publishes the map to PDF, and checks the output.
8. **Checks:** [`checks.py`](checks.py) verifies:
   - the ticket's files, titles and order;
   - the facts from the images;
   - the DITA features used;
   - every style rule;
   - that nothing is left unresolved;
   - for the update, that topics the ticket doesn't affect are unchanged.

   The harness also checks:
   - that each round caught its planted problem;
   - that the wrong suggestion was rejected;
   - that edits were precise: no whole-document rewrites, from the work audit logs;
   - that the tracked or untracked mode was followed;
   - that the publish succeeded.

   `report.json` records each phase's time, cost and edit metrics (scopes, edits, operations, tracked edits, rewrites).

The checker is itself tested offline against a hand-made correct deliverable ([`golden/`](golden/)) and a set of defects ([`test_checks.py`](test_checks.py)).

## The DITA plugin scenarios

[`test_plugin_scenario.py`](test_plugin_scenario.py) tests the [DITA plugin](../../dita-plugin/README.md) with real agents. Each session loads the plugin and uses only its bundled MCP server, confined to the run's folder:

- **Smoke:** a small model reaches the tenant through the plugin's server.
- **Review gate:** an agent told to finish straight away is refused, runs the reviewer, and only then finishes.
- **Refactorings:** three tickets, written as a colleague would, that never name the markup to use:
  - extract a warning repeated in three tasks into a single source;
  - introduce a key for the product name, leaving a file name literal;
  - retype a procedure written as a concept into a task.

[`refactor/checks.py`](refactor/checks.py) grades the delivered content on invariants, not on matching a target, so an agent can choose how to do the work. Published text must stay the same, references must resolve, typing must be correct, and untargeted topics must be unchanged. The graders are tested offline against golden results and injected defects ([`refactor/test_refactor_checks.py`](refactor/test_refactor_checks.py)).

```bash
HERETTO_E2E_MODEL=sonnet pytest -m agent_e2e tests/agent_e2e/test_plugin_scenario.py
```

`HERETTO_E2E_MAX_BUDGET` caps each session's cost in dollars (default 6). A refactoring costs about $0.60 to $0.90 with Sonnet, and the gate test about $0.50.

## Running it

You need:
- the integration settings (`HERETTO_TEST_*`, see [`../integration/README.md`](../integration/README.md));
- a reviewer account, `HERETTO_TEST_REVIEWER_ACCOUNT` and `HERETTO_TEST_REVIEWER_TOKEN`, that can read and write the sandbox;
- the `claude` CLI on `PATH`;
- Pillow (in the `dev` extras).

```bash
pytest -m agent_e2e
```

Optional settings:

| Variable | Default | Meaning |
|---|---|---|
| `HERETTO_TEST_PDF_SCENARIO` | `500009` | Publishing scenario for the PDF |
| `HERETTO_E2E_MODEL` | the CLI's default | Model for every agent session |
| `HERETTO_E2E_PHASE_TIMEOUT` | 2700 | Seconds per agent session |
| `HERETTO_E2E_MAX_TURNS` | 200 | Turns per agent session |

Each run writes transcripts, per-agent configuration and `report.json` (phases, cost, what the reviewer raised, and any problems) to `.agent-e2e-runs/<run>/`. That folder is git-ignored and holds env files with credentials. Run folders accumulate in the sandbox, like the integration tests' folders.

With five agent sessions, a run takes about 9 to 10 minutes and about $5 in agent tokens.
