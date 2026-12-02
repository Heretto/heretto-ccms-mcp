"""The settings app: its security, the settings it writes, and Heretto calls."""

import asyncio
import json
import os

import httpx
import pytest
from starlette.testclient import TestClient

from heretto_ccms_mcp import envfile, settings_app
from heretto_ccms_mcp.client import CredentialsRefused
from heretto_ccms_mcp.orgconfig import Status
from heretto_ccms_mcp.policy import PolicyError

PORT = 48123
SECRET = "s3cret-for-tests"
HEADERS = {"X-Heretto-Settings": "1"}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in list(os.environ):
        if name.upper().startswith("HERETTO_"):
            monkeypatch.delenv(name)
    monkeypatch.setattr(settings_app.config_module, "desktop_access", None)


class StubClient:
    """What the settings page asks Heretto, answered locally."""

    def __init__(self, refuse=False):
        self.refuse = refuse
        self.calls = []
        self.closed = False

    async def check_version(self):
        self.calls.append("version")
        if self.refuse:
            raise CredentialsRefused("refused")
        return "2026.10.23"

    async def get_branches(self, policy=None):
        self.calls.append("branches")
        return [
            {"name": "master", "repository": {"name": "docs"}},
            {"name": "staging", "repository": [{"name": "docs"}]},
        ]

    async def find_folders(self, policy, within, query, limit=50):
        self.calls.append(("folders", within, query))
        return [f"{within}/docs/documents/{query}-guide"]

    async def org_config(self, refresh=False):
        class Config:
            statuses = (
                Status("draft", "Draft", "full"),
                Status("in_review", "In Review", "suggesting"),
            )
            unavailable = None

        return Config()

    async def aclose(self):
        self.closed = True


def make(tmp_path, client=None, factory_calls=None):
    env_file = tmp_path / ".env"
    stub = client or StubClient()

    async def factory(conn):
        if factory_calls is not None:
            factory_calls.append(conn)
        return stub, True

    app = settings_app.build_app(PORT, SECRET, factory, env_file)
    return TestClient(app, base_url=f"http://127.0.0.1:{PORT}"), env_file, stub


def signed_in(test_client):
    response = test_client.get(f"/?k={SECRET}", follow_redirects=False)
    assert response.status_code == 303
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    return test_client


# Security


def test_the_secret_works_once(tmp_path):
    client, _, _ = make(tmp_path)
    signed_in(client)
    again = client.get(f"/?k={SECRET}", follow_redirects=False)
    assert again.status_code == 403
    page = client.get("/")
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    nonce = csp.split("'nonce-")[1].split("'")[0]
    assert f'nonce="{nonce}"' in page.text and "{{nonce}}" not in page.text
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert page.headers["cache-control"] == "no-store"


def test_a_wrong_secret_or_no_cookie_gets_nothing(tmp_path):
    client, _, _ = make(tmp_path)
    assert client.get("/?k=guess", follow_redirects=False).status_code == 403
    assert client.get("/").status_code == 403
    assert client.get("/api/state", headers=HEADERS).status_code == 401


def test_api_needs_cookie_header_host_and_origin(tmp_path):
    client, _, _ = make(tmp_path)
    signed_in(client)
    assert client.get("/api/state", headers=HEADERS).status_code == 200
    assert client.get("/api/state").status_code == 403  # no custom header
    rebinding = client.get("/api/state", headers={**HEADERS, "Host": "evil.test"})
    assert rebinding.status_code == 403
    foreign = client.get(
        "/api/state", headers={**HEADERS, "Origin": "https://evil.test"}
    )
    assert foreign.status_code == 403
    same = client.get(
        "/api/state", headers={**HEADERS, "Origin": f"http://127.0.0.1:{PORT}"}
    )
    assert same.status_code == 200


def test_the_token_is_never_sent_back(tmp_path, keychain):
    client, env_file, _ = make(tmp_path)
    env_file.write_text(
        "HERETTO_ORG=acme\nHERETTO_ACCOUNT=bot@acme.com\nHERETTO_API_TOKEN=tok-in-file\n"
    )
    signed_in(client)
    state = client.get("/api/state", headers=HEADERS)
    assert "tok-in-file" not in state.text
    assert state.json()["connection"]["token_stored"] is True
    assert state.json()["connection"]["token_in_file"] is True


# Places and options -> settings


def test_places_become_place_level_settings():
    changes = settings_app.place_changes(
        [
            {"place": "staging", "level": "suggest", "create": False},
            {"place": "agent-work", "level": "edit", "create": True},
            {"place": "master/docs/drafts", "level": "view", "create": True},
            {"place": "agent-work/docs/frozen", "level": "view", "create": False},
        ],
        "read",
        custom=True,
    )
    assert changes == {
        "HERETTO_ACCESS": "write",
        "HERETTO_WRITE_BRANCHES": "agent-work,staging:suggest",
        "HERETTO_WRITE_PATHS": "agent-work/docs/frozen:view,master/docs/drafts:view+create",
        "HERETTO_READ_BRANCHES": None,
        "HERETTO_READ_PATHS": None,
    }


def test_no_access_elsewhere_lists_every_place_for_reading():
    changes = settings_app.place_changes(
        [
            {"place": "staging", "level": "comment", "create": False},
            {"place": "master/docs/ref", "level": "view", "create": False},
        ],
        "none",
        custom=True,
    )
    assert changes["HERETTO_WRITE_BRANCHES"] == "staging:comment"
    assert changes["HERETTO_READ_BRANCHES"] == "staging"
    assert changes["HERETTO_READ_PATHS"] == "master/docs/ref"
    with pytest.raises(PolicyError, match="at least one place"):
        settings_app.place_changes([], "none", custom=True)


def test_only_read_only_places_means_read_only():
    changes = settings_app.place_changes(
        [{"place": "master", "level": "view", "create": False}], "read", custom=True
    )
    assert changes["HERETTO_ACCESS"] is None
    assert changes["HERETTO_WRITE_BRANCHES"] is None


def test_under_a_profile_access_is_left_to_it():
    changes = settings_app.place_changes(
        [{"place": "dev", "level": "edit", "create": True}], "read", custom=False
    )
    assert changes["HERETTO_ACCESS"] is None
    assert changes["HERETTO_WRITE_BRANCHES"] == "dev"


def test_settings_read_back_as_rows():
    rows, elsewhere = settings_app.places_from(
        {
            "HERETTO_WRITE_BRANCHES": "staging:suggest,dev",
            "HERETTO_WRITE_PATHS": "master/docs/drafts:view+create",
            "HERETTO_READ_PATHS": "master/docs/ref",
        }
    )
    assert elsewhere == "none"
    assert {r["place"]: (r["level"], r["create"], r["kind"]) for r in rows} == {
        "staging": ("suggest", False, "branch"),
        "dev": ("edit", True, "branch"),
        "master/docs/drafts": ("view", True, "folder"),
        "master/docs/ref": ("view", False, "folder"),
    }


def test_options_become_settings():
    changes = settings_app.option_changes(
        {
            "agent_id": " claude-docs ",
            "suggest_only": True,
            "own_statuses": ["Draft"],
            "protect_status": ["published"],
            "style_guide": "",
            "beta_features": ["publishing", "translation"],
            "publish_scenarios": "500009",
        }
    )
    assert changes["HERETTO_AGENT_ID"] == "claude-docs"
    assert changes["HERETTO_SUGGEST_ONLY"] == "true"
    assert changes["HERETTO_OWN_STATUSES"] is None  # the default
    assert changes["HERETTO_PROTECT_STATUS"] == "published"
    assert changes["HERETTO_STYLE_GUIDE"] is None
    assert changes["HERETTO_ENABLE_TOOLS"] == (
        "create_localization_job,download_publish_output,get_publish_job,"
        "list_publishing_scenarios,publish"
    )
    assert changes["HERETTO_PUBLISH_SCENARIOS"] == "500009"
    with pytest.raises(PolicyError, match="at least one status"):
        settings_app.option_changes({"own_statuses": []})


FORM = {
    "connection": {"org": "acme", "account": "bot@acme.com", "token": "new-token"},
    "profile": "",
    "places": [
        {"place": "staging", "level": "suggest", "create": False},
        {"place": "agent-work", "level": "edit", "create": True},
    ],
    "elsewhere": "read",
    "options": {
        "agent_id": "claude-docs",
        "own_statuses": ["draft", "in_review"],
        "protect_status": [],
        "beta_features": [],
    },
}


def test_save_writes_settings_and_the_token_goes_to_the_keychain(tmp_path, keychain):
    client, env_file, _ = make(tmp_path)
    env_file.write_text("# keep me\nHERETTO_WHEN_LOCKED=wait\n")
    signed_in(client)
    result = client.post("/api/save", json={"form": FORM}, headers=HEADERS).json()
    assert result["ok"], result
    text = env_file.read_text()
    assert "# keep me" in text and "HERETTO_WHEN_LOCKED=wait" in text
    assert "new-token" not in text
    assert envfile.read(env_file) | {} == {
        "HERETTO_WHEN_LOCKED": "wait",
        "HERETTO_ORG": "acme",
        "HERETTO_ACCOUNT": "bot@acme.com",
        "HERETTO_ACCESS": "write",
        "HERETTO_WRITE_BRANCHES": "agent-work,staging:suggest",
        "HERETTO_AGENT_ID": "claude-docs",
        "HERETTO_OWN_STATUSES": "draft,in_review",
    }
    assert "new-token" in keychain.entries.values()
    assert "new-token" not in json.dumps(result)
    assert result["state"]["places"]


def test_save_refuses_what_the_server_would_refuse(tmp_path):
    client, env_file, _ = make(tmp_path)
    signed_in(client)
    form = {**FORM, "profile": "sandbox", "places": []}
    result = client.post("/api/save", json={"form": form}, headers=HEADERS).json()
    assert not result["ok"]
    assert any("HERETTO_WRITE_PATHS" in p["message"] for p in result["problems"])
    assert not env_file.exists()
    bad = {**FORM, "connection": {**FORM["connection"], "base_url": "http://x"}}
    problems = client.post("/api/validate", json={"form": bad}, headers=HEADERS).json()[
        "problems"
    ]
    assert problems and problems[0]["field"] == "HERETTO_BASE_URL"


def test_settings_from_the_environment_are_not_written(tmp_path, monkeypatch):
    monkeypatch.setenv("HERETTO_ORG", "acme")
    client, env_file, _ = make(tmp_path)
    signed_in(client)
    state = client.get("/api/state", headers=HEADERS).json()
    assert state["fixed"] == ["HERETTO_ORG"]
    form = {**FORM, "connection": {"account": "bot@acme.com"}}
    assert client.post("/api/save", json={"form": form}, headers=HEADERS).json()["ok"]
    assert "HERETTO_ORG" not in envfile.read(env_file)


# Heretto


def test_branches_folders_and_statuses(tmp_path, keychain):
    client, _, stub = make(tmp_path)
    signed_in(client)
    body = {"connection": FORM["connection"]}
    branches = client.post("/api/branches", json=body, headers=HEADERS).json()
    assert branches == {
        "branches": [
            {"name": "master", "repositories": ["docs"]},
            {"name": "staging", "repositories": ["docs"]},
        ]
    }
    folders = client.post(
        "/api/folders",
        json={**body, "within": "master/docs", "query": "install"},
        headers=HEADERS,
    ).json()
    assert folders == {"folders": ["master/docs/docs/documents/install-guide"]}
    statuses = client.post("/api/statuses", json=body, headers=HEADERS).json()
    assert [s["name"] for s in statuses["statuses"]] == ["draft", "in_review"]
    tested = client.post("/api/test-connection", json=body, headers=HEADERS).json()
    assert tested["ok"] and "2026.10.23" in tested["message"]
    assert stub.closed


def test_a_refused_sign_in_stops_further_calls(tmp_path):
    calls = []
    client, _, _ = make(tmp_path, StubClient(refuse=True), calls)
    signed_in(client)
    body = {"connection": FORM["connection"]}
    first = client.post("/api/test-connection", json=body, headers=HEADERS)
    assert first.status_code == 409 and "30 minutes" in first.json()["error"]
    second = client.post("/api/test-connection", json=body, headers=HEADERS)
    assert second.status_code == 409
    assert len(calls) == 1  # Heretto wasn't asked again
    other = {"connection": {**FORM["connection"], "token": "a-new-one"}}
    client.post("/api/test-connection", json=other, headers=HEADERS)
    assert len(calls) == 2  # a new token may be tried


def test_heretto_needs_an_org_and_account(tmp_path):
    client, _, _ = make(tmp_path)
    signed_in(client)
    response = client.post("/api/branches", json={}, headers=HEADERS)
    assert response.status_code == 422


# Apps


def test_connect_desktop_merges_and_backs_up(tmp_path, monkeypatch):
    config = tmp_path / "claude_desktop_config.json"
    config.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "a": 1}))
    result = settings_app.connect_desktop(tmp_path / ".env", config)
    data = json.loads(config.read_text())
    assert data["a"] == 1 and data["mcpServers"]["other"] == {"command": "x"}
    entry = data["mcpServers"]["heretto-ccms"]
    assert entry["env"] == {"HERETTO_ENV_FILE": str(tmp_path / ".env")}
    assert result["backup"] and json.loads(open(result["backup"]).read())["a"] == 1


def test_connect_desktop_leaves_broken_json_alone(tmp_path):
    config = tmp_path / "claude_desktop_config.json"
    config.write_text("{not json")
    with pytest.raises(ValueError, match="isn't valid JSON"):
        settings_app.connect_desktop(tmp_path / ".env", config)
    assert config.read_text() == "{not json"


def test_extension_users_are_already_connected(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_app.config_module, "desktop_access", "read")
    client, _, _ = make(tmp_path)
    signed_in(client)
    desktop = client.get("/api/state", headers=HEADERS).json()["clients"][0]
    assert desktop["connected"] and desktop["via_extension"]
    done = client.post("/api/connect/claude-desktop", json={}, headers=HEADERS)
    assert done.json()["message"] == "Connected through the extension."


# Running


async def test_serves_on_localhost_and_stops_when_idle(tmp_path):
    app = await settings_app.start(env_file=tmp_path / ".env", idle_seconds=1)
    try:
        assert app.url.startswith("http://127.0.0.1:")
        async with httpx.AsyncClient() as http:
            first = await http.get(app.url, follow_redirects=False)
            assert first.status_code == 303
        await asyncio.wait_for(app.wait(), 10)
        assert app.closed
    finally:
        await app.stop()


async def test_done_stops_it(tmp_path):
    app = await settings_app.start(env_file=tmp_path / ".env", idle_seconds=2)
    try:
        async with httpx.AsyncClient(follow_redirects=True) as http:
            await http.get(app.url)
            base = app.url.split("/?")[0]
            done = await http.post(f"{base}/api/done", headers=HEADERS)
            assert done.json() == {"ok": True}
        await asyncio.wait_for(app.wait(), 10)
    finally:
        await app.stop()


def test_own_profiles_are_offered_with_the_built_in_ones(tmp_path, monkeypatch):
    from heretto_ccms_mcp.settings_app import _profiles

    monkeypatch.setenv("HERETTO_STATE_DIR", str(tmp_path))
    folder = tmp_path / "profiles"
    folder.mkdir()
    (folder / "acme-reviewers.toml").write_text(
        'name = "Acme reviewers"\ndescription = "Acme review team."\n'
        '[settings]\naccess = "write"\nsuggest_only = true\n'
    )
    (folder / "broken.toml").write_text("not toml [")
    found = {p["id"]: p for p in _profiles()}
    assert {"researcher", "maintainer", "acme-reviewers"} <= set(found)
    assert found["acme-reviewers"]["own"] is True
    assert found["acme-reviewers"]["description"] == "Acme review team."
    assert "broken" not in found
