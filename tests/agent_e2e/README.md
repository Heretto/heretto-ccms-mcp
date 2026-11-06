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

With five agent sessions, a run takes roughly 15 to 25 minutes and a few dollars in agent tokens.
