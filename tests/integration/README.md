# Integration tests

These tests run every operation against a real Heretto instance. They are excluded from the default `pytest` run.

```bash
pytest -m integration
```

## Configuration

Set these environment variables, or put them in a git-ignored env file. The default file is `testing.env` in the repo root; point `HERETTO_TEST_ENV_FILE` elsewhere to use another. Environment variables take precedence over the file.

| Variable | Meaning |
|---|---|
| `HERETTO_TEST_BASE_URL` | Instance URL, e.g. `https://example.heretto.com` |
| `HERETTO_TEST_ORG` | Organization id (the `{org}` in `/db/organizations/{org}/...`) |
| `HERETTO_TEST_ACCOUNT` / `HERETTO_TEST_API_TOKEN` | A dedicated test account and its API token |
| `HERETTO_TEST_FOLDER_UUID` | The sandbox folder. **All writes go under it.** |
| `HERETTO_TEST_REVIEWER_ACCOUNT` / `HERETTO_TEST_REVIEWER_TOKEN` | Optional: a second account that plays a person reviewing the agent's work (`reviewer_client` fixture, writes only in the run folder). Tests that need it are skipped without it. |

If anything is missing, every integration test is skipped with the reason. The instance must be on the `2026.xx.xx` platform.

## Safety

- **Run folder:** each run creates `it-<UTC timestamp>-<random>` inside the sandbox, and each test gets its own subfolder there (`sandbox` fixture).
- **Policy-enforced:** the live clients use the server's own safety policy, which allows writes **only inside the run folder**. A test that tries to write anywhere else fails with `PolicyDenied`. The bootstrap client that creates the run folder can write only in the sandbox.
- **Denial tests stay in test space:** `test_policy_live.py` targets the sandbox root, so even a policy bug could not touch real content.
- **No automatic cleanup:** the V1 API has no delete, so run folders accumulate in the sandbox. Their names start with the UTC time, which makes old ones easy to find and remove by hand.

## Fixtures

| Fixture | Scope | What it gives you |
|---|---|---|
| `live_config` | session | The `LiveConfig` |
| `run_folder` | session | `(folder_id, path)` of this run's folder |
| `live_client` | session | `HerettoCCMSClient`: reads anywhere, writes only in the run folder |
| `scoped_client` | session | Reads and writes only in the run folder (`default_access = "none"`) |
| `sandbox` | test | A `Sandbox`: a fresh folder for this test, plus helpers |
| `work_manager` / `make_work_manager` | test | `WorkManager`s on the live client, each with its own local state |
| `tools` | test | `Tools`: calls MCP tools through the server's real handlers, including the unit-of-work tools |

All async tests share one session event loop, set in `conftest.py`.

## Helpers (`harness.py`)

- **`Sandbox`** has `subfolder(name)`, `create_topic(name, title, body, commit_id=, metadata=)`, `create_map(name, title, hrefs)`, `metadata(id)` (a flat dict) and `search_uri` (to confine searches).
- **`dita_topic(...)` / `dita_map(...)`** produce minimal valid DITA.
- **`eventually(check, timeout=90, interval=3)`** retries until `check()` returns something truthy, with waits that grow. An error other than an AssertionError ends the wait.
- A run stops itself after 3 connection failures in a row. Check the network before blaming the server. Search indexing is eventually consistent, so poll for search results rather than sleeping.
- **`Tools.call(tool, **arguments)`** returns parsed JSON or text, and raises `ToolError` on `isError`.

## Writing workflow tests

Put multi-step scenarios in a new `test_workflow_*.py`. Build them from `sandbox` and `tools` so they exercise what an agent would actually do:

```python
async def test_author_review_cycle(sandbox, tools):
    review = await sandbox.subfolder("review")
    doc_id = await review.create_topic("guide.dita", "Guide", "draft text")

    await tools.call("begin_work", title="Author: first draft", intent="...")
    await tools.call("update_metadata", document_id=doc_id,
                     metadata={"status": "in_review"}, reason="Ready for review")
    report = await tools.call("finish_work", summary="Draft submitted")

    assert (await review.metadata(doc_id))["status"] == "in_review"
    assert report["documents_changed"] == [doc_id]
```

Branch creation and merge aren't in the client yet. When they're added, give them a fixture that creates a throwaway branch per test, and widen the live client's write scope to that branch only.
