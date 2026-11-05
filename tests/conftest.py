"""Shared fixtures. All HTTP goes through httpx.MockTransport - no network access."""

import httpx
import pytest

from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.client import HerettoCCMSClient
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.policy import Access, Policy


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
        heretto_account="user@example.com",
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
    monkeypatch.setattr(server_module, "settings", settings)
    monkeypatch.setattr(server_module, "client", client)
    return server_module
