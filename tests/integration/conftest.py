"""Fixtures for integration tests against a live Heretto instance.

Run with ``pytest -m integration``. Configuration: see harness.load_config.
"""

import logging
from pathlib import Path

import pytest
import pytest_asyncio
from pytest_asyncio import is_async_test

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.policy import PolicyConfig, build_policy
from heretto_ccms_mcp.state import AgentState
from heretto_ccms_mcp.workflow import WorkManager, build_workflow_settings

from .harness import (
    ConnectionWatch,
    LiveConfig,
    Sandbox,
    Tools,
    check_account,
    load_config,
    load_reviewer,
    run_id,
    safe_name,
)

logger = logging.getLogger(__name__)

HERE = Path(__file__).parent
connection = ConnectionWatch()


def pytest_collection_modifyitems(items):
    session_loop = pytest.mark.asyncio(loop_scope="session")
    for item in items:
        if HERE in Path(item.fspath).parents:
            item.add_marker(pytest.mark.integration)
            # Live clients are shared across the session, so tests share its
            # loop. append=False puts this ahead of the auto-mode marker.
            if is_async_test(item):
                item.add_marker(session_loop, append=False)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if HERE not in Path(item.fspath).parents or report.skipped:
        return
    if report.when == "call" or report.failed:
        error = call.excinfo.value if call.excinfo else None
        if connection.saw(report.passed, error):
            item.session.shouldstop = (
                "Stopped: the connection to Heretto is failing. Check the network "
                "before blaming the server."
            )


session_fixture = pytest_asyncio.fixture(scope="session", loop_scope="session")


@pytest.fixture(scope="session")
def live_config() -> LiveConfig:
    config, reason = load_config()
    if config is None:
        pytest.skip(reason)
    return config


@pytest.fixture(scope="session")
def live_settings(live_config, tmp_path_factory) -> Settings:
    return Settings(
        _env_file=None,
        heretto_org=live_config.org,
        heretto_user=live_config.account,
        heretto_api_token=live_config.api_token,
        heretto_base_url=live_config.base_url,
        # Never the user's own state folder: it may hold a saved access-picker
        # choice or a journal for the same account.
        heretto_state_dir=str(tmp_path_factory.mktemp("server-state")),
        # Never a dialog or browser page on the machine running the tests.
        heretto_ask_with="none",
        # The live suite exercises every tool, beta ones included.
        heretto_enable_tools=",".join(sorted(server_module.BETA_TOOLS)),
    )


async def make_client(settings: Settings, org: str, policy: dict) -> HerettoCCMSClient:
    """A live client whose policy is built exactly as the server builds one."""
    client = HerettoCCMSClient(settings)
    client.policy = await build_policy(
        PolicyConfig(version=1, **policy), org, client.resolve_folder_uri
    )
    return client


@session_fixture
async def run_folder(live_settings, live_config):
    """A fresh folder for this test run inside the configured sandbox.

    The API has no delete, so run folders accumulate; their names start with the
    UTC time so old ones are easy to find and clear out.
    """
    check_account(
        live_config.base_url, live_config.account, live_config.api_token, "test"
    )
    bootstrap = await make_client(
        live_settings,
        live_config.org,
        {
            "access": "write",
            "scope": [{"folder": live_config.sandbox_folder, "access": "write"}],
        },
    )
    try:
        version = await bootstrap.check_version()
        name = run_id()
        folder_id = await bootstrap.create_folder(live_config.sandbox_folder, name)
        path = await bootstrap.resolve_folder_uri(folder_id)
    finally:
        await bootstrap.aclose()
    logger.warning(f"Integration run folder {path} ({folder_id}) on {version}")
    return folder_id, path


@session_fixture
async def live_client(live_settings, live_config, run_folder):
    """Reads anywhere; writes only inside this run's folder."""
    client = await make_client(
        live_settings,
        live_config.org,
        {
            "access": "write",
            "default_access": "read",
            "scope": [{"folder": run_folder[0], "access": "write"}],
        },
    )
    yield client
    await client.aclose()


@session_fixture
async def scoped_client(live_settings, live_config, run_folder):
    """Reads and writes only inside this run's folder."""
    client = await make_client(
        live_settings,
        live_config.org,
        {
            "access": "write",
            "default_access": "none",
            "scope": [{"folder": run_folder[0], "access": "write"}],
        },
    )
    yield client
    await client.aclose()


@session_fixture
async def reviewer_client(live_config, run_folder, tmp_path_factory):
    """The second test account, playing a person reviewing the agent's work:
    it writes only inside this run's folder."""
    account, token = load_reviewer()
    if not (account and token):
        pytest.skip("no reviewer account (HERETTO_TEST_REVIEWER_ACCOUNT, _TOKEN)")
    check_account(live_config.base_url, account, token, "reviewer")
    settings = Settings(
        _env_file=None,
        heretto_org=live_config.org,
        heretto_user=account,
        heretto_api_token=token,
        heretto_base_url=live_config.base_url,
        heretto_state_dir=str(tmp_path_factory.mktemp("reviewer-state")),
    )
    client = await make_client(
        settings,
        live_config.org,
        {
            "access": "write",
            "default_access": "none",
            "scope": [{"folder": run_folder[0], "access": "write"}],
        },
    )
    yield client
    await client.aclose()


@pytest_asyncio.fixture(loop_scope="session")
async def sandbox(live_client, live_config, run_folder, request) -> Sandbox:
    """A new folder for this test inside the run folder."""
    run = Sandbox(live_client, run_folder[0], run_folder[1], live_config.org)
    return await run.subfolder(safe_name(request.node.name))


@pytest.fixture
def make_work_manager(live_client, tmp_path):
    """WorkManagers on the live client, each with its own local state."""

    def make(name: str = "default", **config) -> WorkManager:
        # The tests are about what happens once these are allowed; asking
        # first has tests of its own (test_approvals_live.py).
        config.setdefault(
            "actions",
            {
                "resolve_suggestion": "allow",
                "archive_comment": "allow",
                "rewrite_document": "allow",
                "publish": "allow",
                "translation": "allow",
            },
        )
        return WorkManager(
            live_client,
            build_workflow_settings(PolicyConfig(version=1, **config)),
            AgentState(tmp_path / name, "integration"),
            agent_id="integration-tests",
            user="integration-owner@example.com",
            client_info=lambda: "pytest",
        )

    return make


@pytest.fixture
def work_manager(make_work_manager) -> WorkManager:
    return make_work_manager()


@pytest.fixture
def tools(monkeypatch, live_client, live_settings, work_manager) -> Tools:
    """The MCP server's tool handlers, wired to the live client."""
    monkeypatch.setattr(server_module.here, "client", live_client)
    monkeypatch.setattr(server_module.here, "settings", live_settings)
    monkeypatch.setattr(server_module.here, "manager", work_manager)
    monkeypatch.setattr(server_module.here, "documents", work_manager.documents)
    # As initialize() leaves them: the settings' access, no picker choice.
    monkeypatch.setattr(server_module.here, "ceiling", live_client.policy)
    monkeypatch.setattr(server_module.here, "access_picks", None)
    monkeypatch.setattr(server_module.here, "picks_seen", None)
    return Tools(server_module)
