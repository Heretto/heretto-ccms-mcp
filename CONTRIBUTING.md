# Contributing

Install for development, and run the offline tests (every HTTP call goes to a mock):

```bash
pip install -e ".[dev]"
pytest
```

Integration tests run every operation against a real Heretto instance. They write only in a sandbox folder that you choose. Set the `HERETTO_TEST_*` variables (see [`tests/integration/README.md`](tests/integration/README.md)), then run `pytest -m integration`.

Format and check the code:

```bash
black src/ tests/
ruff check src/ tests/
```

Build the Claude Desktop extension with `python desktop-extension/build.py`. It needs [uv](https://docs.astral.sh/uv/) and Node, and writes `dist/heretto-ccms-<version>.mcpb`. To build one with a profile for a team, see [DEPLOYING.md](docs/DEPLOYING.md).

The MCP server needs Python 3.11 or later and installs its own dependencies (see `pyproject.toml`).

Agent stories (real agents doing documentation work on a test corpus) are in [`tests/agent_e2e/stories/`](tests/agent_e2e/stories/README.md).
