"""Hosted mode: over HTTP, each request runs as the person it's for."""

import asyncio
import contextlib
import socket
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from heretto_ccms_mcp import hosted, server


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.asynccontextmanager
async def running(app):
    """Serve `app` on a free port; `app` may be a function of the base URL
    that returns the app (for apps that must know their own address)."""
    port = free_port()
    if getattr(app, "wants_url", False):
        app = app(f"http://127.0.0.1:{port}")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    web = uvicorn.Server(config)
    task = asyncio.create_task(web.serve())
    while not web.started:
        await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        web.should_exit = True
        await task


@contextlib.asynccontextmanager
async def session_as(url, who):
    async with httpx.AsyncClient(headers={"x-test-person": who}) as http:
        async with streamable_http_client(url, http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


def reader_only() -> server.Person:
    """A person who can only read documents (no Heretto needed)."""
    person = server.Person()
    person.settings = SimpleNamespace(
        heretto_style_guide=None, heretto_enable_tools=None, heretto_disable_tools=None
    )
    person.client = SimpleNamespace(
        policy=SimpleNamespace(possible=lambda operation: operation == "get_document")
    )
    return person


def in_repair() -> server.Person:
    person = server.Person()
    person.repair_problem = "HERETTO_ORG is missing"
    return person


async def test_each_request_runs_as_its_person():
    people = {"ana": reader_only(), "ben": in_repair()}
    asked = []

    async def resolver(request):
        who = request.headers.get("x-test-person")
        asked.append(who)
        return people[who]

    async with running(hosted.build_app(resolver)) as url:
        async with session_as(url, "ana") as ana, session_as(url, "ben") as ben:
            ana_tools, ben_tools = await asyncio.gather(ana.list_tools(), ben.list_tools())

    ana_names = {t.name for t in ana_tools.tools}
    ben_names = {t.name for t in ben_tools.tools}
    assert "get_document" in ana_names and "update_document_content" not in ana_names
    assert ben_names == {"open_settings"}
    assert set(asked) == {"ana", "ben"}
    assert server.person_for_request is None  # undone when the app stops
    assert server._person.get() is server._local


async def test_a_request_for_no_one_is_refused():
    async def resolver(request):
        raise server.PolicyDenied("Not signed in")

    async with running(hosted.build_app(resolver)) as url:
        async with session_as(url, "nobody") as session:
            with pytest.raises(Exception, match="Not signed in"):
                await session.list_tools()


def test_serve_explains_unusable_settings_without_their_values(monkeypatch, capsys):
    """(2026-12-14 review) A traceback isn't an answer, and the settings may
    hold a token."""
    from heretto_ccms_mcp import config

    monkeypatch.setattr(
        hosted,
        "get_settings",
        lambda: config.Settings(
            _env_file=None,
            heretto_org="test-org",
            heretto_user="user@example.com",
            heretto_api_token="secret-token-value",
            heretto_base_url="http://plain.example",
        ),
    )
    with pytest.raises(SystemExit):
        hosted.serve(["--public-url", "https://h.example"])
    err = capsys.readouterr().err
    assert "settings can't be used" in err
    assert "secret-token-value" not in err and "Traceback" not in err


def test_serve_runs_for_one_person_on_this_computer_only(monkeypatch, tmp_path):
    """What `serve` sets up (area 7 of the 2026-12-14 scan): loopback, no
    trust in forwarded headers, only HERETTO_USER, the agent account refused,
    approvals in a dialog here, private files in the state folder."""
    from heretto_ccms_mcp import config

    def settings():
        return config.Settings(
            _env_file=None,
            heretto_org="test-org",
            heretto_user="Casey@Example.com",
            heretto_agent_account="agent@example.com",
            heretto_api_token="not-a-real-password",
            heretto_state_dir=str(tmp_path / "state"),
        )

    ran = {}
    monkeypatch.setattr(hosted, "get_settings", settings)
    monkeypatch.setattr(
        hosted, "build_signed_in_app", lambda sign_in, resolve: (sign_in, resolve)
    )
    monkeypatch.setattr(
        uvicorn, "run", lambda app, **options: ran.update(app=app, **options)
    )
    assert hosted.serve(["--public-url", "https://h.example"]) == 0
    assert ran["host"] == "127.0.0.1" and ran["proxy_headers"] is False
    sign_in, resolve = ran["app"]
    assert sign_in.allowed == {"casey@example.com"}
    assert sign_in.agent_accounts == {"agent@example.com"}
    assert sign_in.clients_file == tmp_path / "state" / "hosted-clients.json"
    assert sign_in.sessions_file == tmp_path / "state" / "hosted-sessions.json"
    person = resolve("casey@example.com")
    assert person is not None and resolve("someone@example.com") is None
    assert person.load_settings().heretto_ask_with == "dialog"
    with pytest.raises(SystemExit):
        hosted.serve(["--public-url", "http://h.example"])


def test_google_sign_in_is_for_the_persons_own_domain(monkeypatch, tmp_path):
    from heretto_ccms_mcp import config

    monkeypatch.setattr(
        hosted,
        "get_settings",
        lambda: config.Settings(
            _env_file=None,
            heretto_org="test-org",
            heretto_user="casey@acme.example",
            heretto_agent_account="agent@acme.example",
            heretto_api_token="not-a-real-password",
            heretto_state_dir=str(tmp_path / "state"),
        ),
    )
    client_file = tmp_path / "client.json"
    client_file.write_text('{"web": {"client_id": "c", "client_secret": "s"}}')
    client_file.chmod(0o600)
    ran = {}
    monkeypatch.setattr(hosted, "build_signed_in_app", lambda s, r: s)
    monkeypatch.setattr(uvicorn, "run", lambda app, **o: ran.update(app=app))
    hosted.serve(
        ["--public-url", "https://h.example", "--google-client-file", str(client_file)]
    )
    assert ran["app"].google.domain == "acme.example"


async def test_hosted_shows_no_server_paths_and_opens_nothing_here(monkeypatch):
    """A remote person mustn't see the server's settings file, or open the
    settings page in a browser on the server's computer."""
    monkeypatch.setattr(server.here, "load_settings", lambda: None)
    monkeypatch.setattr(server, "_client_shows_apps", lambda: True)
    assert server._settings_signature() is None
    assert not server._app_available("settings_open")
    with pytest.raises(server.PolicyDenied, match="hosted"):
        server._open_settings_panel()
