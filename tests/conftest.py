"""Shared fixtures. All HTTP goes through httpx.MockTransport - no network access."""

import httpx
import keyring
import keyring.errors
import pytest
from keyring.backend import KeyringBackend

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.policy import Access, Policy


class MemoryKeychain(KeyringBackend):
    """A system keychain for tests, so they never touch the real one."""

    priority = 1

    def __init__(self):
        super().__init__()
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.entries.get((service, username))

    def set_password(self, service, username, password):
        self.entries[(service, username)] = password

    def delete_password(self, service, username):
        if self.entries.pop((service, username), None) is None:
            raise keyring.errors.PasswordDeleteError(username)


@pytest.fixture(autouse=True)
def keychain():
    previous = keyring.get_keyring()
    memory = MemoryKeychain()
    keyring.set_keyring(memory)
    yield memory
    keyring.set_keyring(previous)


class MockAPI:
    """Fake Heretto API: register responses by (method, path), inspect requests."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self._responses: dict[tuple[str, str], httpx.Response] = {}
        self._sequences: dict[tuple[str, str], list] = {}

    def add(self, method: str, path: str, status: int = 200, **kwargs) -> None:
        """Register a response. kwargs go to httpx.Response (text, json, content, headers)."""
        self._responses[(method, path)] = httpx.Response(status, **kwargs)

    def add_sequence(self, method: str, path: str, bodies: list) -> None:
        """Register JSON responses returned one after another (the last repeats)."""
        self._sequences[(method, path)] = list(bodies)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = (request.method, request.url.path)
        if key in self._sequences:
            bodies = self._sequences[key]
            return httpx.Response(
                200, json=bodies.pop(0) if len(bodies) > 1 else bodies[0]
            )
        if key not in self._responses:
            return httpx.Response(404, text=f"No mock for {key}")
        return self._responses[key]

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        heretto_org="test-org",
        heretto_user="user@example.com",
        heretto_api_token="not-a-real-password",
    )


@pytest.fixture
def api() -> MockAPI:
    return MockAPI()


@pytest.fixture
def policy() -> Policy:
    """Unrestricted, so API-behaviour tests aren't about policy. Override per test."""
    return Policy(access=Access.WRITE, default_access=Access.WRITE)


@pytest.fixture
async def client(settings, api, policy):
    http = httpx.AsyncClient(transport=httpx.MockTransport(api.handler))
    ccms = HerettoCCMSClient(settings, http_client=http, policy=policy)
    yield ccms
    await ccms.aclose()


@pytest.fixture
def server(monkeypatch, settings, client):
    """The server module wired to the mocked client."""
    monkeypatch.setattr(server_module.here, "settings", settings)
    monkeypatch.setattr(server_module.here, "client", client)
    return server_module


@pytest.fixture(autouse=True)
def no_browser(monkeypatch):
    """Tests never open the person's browser: an approval page would wait for
    an answer. Tests that ask use their own asker."""
    import webbrowser

    from heretto_ccms_mcp import approvals

    async def nobody(self, question, choices):
        return None

    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: False)
    monkeypatch.setattr(approvals.BrowserAsker, "ask", nobody)
    monkeypatch.setattr(approvals.DialogAsker, "ask", nobody)


@pytest.fixture(autouse=True)
def refused_sign_ins_in_tmp(tmp_path, monkeypatch):
    """Refused sign-ins are remembered in the state folder: never the real
    one in tests."""
    from heretto_ccms_mcp import refusals

    folder = tmp_path / "refusals"
    monkeypatch.setattr(
        refusals, "_path", lambda state_dir: folder / refusals.FILE_NAME
    )
