# Agent scenario test

`pytest -m agent_e2e` runs the whole content-operations workflow with real agents (headless Claude Code), against the live test tenant:

1. **Author:** turns [`scenario/ticket.md`](scenario/ticket.md) and its two generated images into a DITA map in a new sandbox folder. It reads the style guide, uploads the images, and writes the topics, glossary and map.
2. **Planted defect:** the harness adds a banned word to the first step of the installing task.
3. **Reviewer:** on a second account, reviews against the ticket and [`examples/style-guide.md`](../../examples/style-guide.md) with draft comments and suggestions.
4. **Fix:** the author resolves every draft comment and suggestion, publishes the map to PDF, and checks the output.
5. **Checks:** [`checks.py`](checks.py) verifies:
   - the ticket's files, titles and order;
   - the facts from the images;
   - the DITA features used;
   - every style rule;
   - that nothing is left unresolved.

   The harness also checks that the reviewer caught the planted defect and that the publish succeeded.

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
| `HERETTO_E2E_MODEL` | the CLI's default | Model for all three agents |
| `HERETTO_E2E_PHASE_TIMEOUT` | 2700 | Seconds per agent session |
| `HERETTO_E2E_MAX_TURNS` | 200 | Turns per agent session |

Each run writes transcripts, per-agent configuration and `report.json` (phases, cost, what the reviewer raised, and any problems) to `.agent-e2e-runs/<run>/`. That folder is git-ignored and holds env files with credentials. Run folders accumulate in the sandbox, like the integration tests' folders.

The first full run took 7 minutes and cost about $3 in agent tokens.
