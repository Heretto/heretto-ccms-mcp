"""The settings app: its security, the settings it writes, and Heretto calls."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from heretto_ccms_mcp import envfile, settings_app
from heretto_ccms_mcp.client import CredentialsRefused
from heretto_ccms_mcp.orgconfig import ContentType, Status, Template
from heretto_ccms_mcp.policy import PolicyError

PORT = 48123
SECRET = "s3cret-for-tests"
HEADERS: dict = {}  # signed_in() sets the session header on the client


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
            content_types = (ContentType("Task", True), ContentType("Glossary", False))
            templates = (Template("Task", "", "Task", "t1", None),)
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
    """Swap the one-time secret for a session token, as the page does."""
    response = test_client.post("/api/session", json={"k": SECRET})
    assert response.status_code == 200
    assert "set-cookie" not in response.headers  # no cookie: not port-scoped
    test_client.headers["X-Heretto-Session"] = response.json()["session"]
    return test_client


# Security


def test_the_secret_works_once(tmp_path):
    client, _, _ = make(tmp_path)
    signed_in(client)
    again = client.post("/api/session", json={"k": SECRET})
    assert again.status_code == 401
    assert "already used" in again.json()["error"]


def test_the_page_holds_nothing_and_is_locked_down(tmp_path):
    client, _, _ = make(tmp_path)
    page = client.get("/")  # no secret needed: the data is behind the API
    assert page.status_code == 200
    csp = page.headers["content-security-policy"]
    nonce = csp.split("'nonce-")[1].split("'")[0]
    assert f'nonce="{nonce}"' in page.text and "{{nonce}}" not in page.text
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert page.headers["cache-control"] == "no-store"
    assert client.get("/", headers={"Host": "evil.test"}).status_code == 403


@pytest.mark.parametrize("secret", ["guess", "ŝecret-ünicode", ""])
def test_a_wrong_secret_gets_nothing(tmp_path, secret):
    client, _, _ = make(tmp_path)
    assert client.post("/api/session", json={"k": secret}).status_code == 401
    assert client.get("/api/state").status_code == 401


def test_a_cookie_is_never_enough(tmp_path):
    client, _, _ = make(tmp_path)
    token = signed_in(client).headers.pop("X-Heretto-Session")
    client.cookies.set("heretto_settings", token)
    assert client.get("/api/state").status_code == 401


def test_non_ascii_session_headers_are_refused_not_crashed(tmp_path):
    client, _, _ = make(tmp_path)
    signed_in(client)
    bad = client.get(
        "/api/state", headers={"X-Heretto-Session": "tökén".encode("latin-1")}
    )
    assert bad.status_code == 401


def test_api_needs_the_session_host_and_origin(tmp_path):
    client, _, _ = make(tmp_path)
    signed_in(client)
    assert client.get("/api/state").status_code == 200
    rebinding = client.get("/api/state", headers={"Host": "evil.test"})
    assert rebinding.status_code == 403
    foreign = client.get("/api/state", headers={"Origin": "https://evil.test"})
    assert foreign.status_code == 403
    same = client.get("/api/state", headers={"Origin": f"http://127.0.0.1:{PORT}"})
    assert same.status_code == 200


def test_only_authenticated_calls_keep_the_page_open(tmp_path):
    client, _, _ = make(tmp_path)
    session = client.app.state.session
    session.last_used = 0
    client.get("/")
    client.get("/api/state")  # refused: no session
    assert session.last_used == 0
    signed_in(client)
    assert session.last_used > 0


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
        "HERETTO_WRITE_PATHS": "agent-work/docs/frozen:read,master/docs/drafts:read+create",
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
    assert changes["HERETTO_OWN_STATUSES"] == "Draft"  # as chosen: no default
    assert changes["HERETTO_PROTECT_STATUS"] == "published"
    assert changes["HERETTO_STYLE_GUIDE"] is None
    assert changes["HERETTO_ENABLE_TOOLS"] == (
        "create_localization_job,download_publish_output,get_publish_job,"
        "list_publishing_scenarios,publish"
    )
    assert changes["HERETTO_PUBLISH_SCENARIOS"] == "500009"
    # None chosen: Heretto's first status that allows edits, at begin_work.
    assert (
        settings_app.option_changes({"own_statuses": []})["HERETTO_OWN_STATUSES"]
        is None
    )


FORM = {
    "connection": {
        "org": "acme",
        "account": "bot@acme.com",
        "accountable_user": "jane@acme.com",
        "token": "new-token",
    },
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
        "HERETTO_ACCOUNTABLE_USER": "jane@acme.com",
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
    # In the page's words, on the field it's about.
    [problem] = result["problems"]
    assert problem == {
        "message": "The “Sandbox” setup needs a folder to work in: add one under "
        "“Where Claude works”.",
        "field": "HERETTO_WRITE_PATHS",
    }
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
    form = {
        **FORM,
        "connection": {"account": "bot@acme.com", "accountable_user": "jane@acme.com"},
    }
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
    assert statuses["content_types"] == ["Task"]  # creatable ones only
    assert statuses["templates"] == [{"label": "Task", "content_type": "Task"}]
    tested = client.post("/api/test-connection", json=body, headers=HEADERS).json()
    assert tested["ok"] and "2026.10.23" in tested["message"]
    assert stub.closed


def test_a_refused_sign_in_stops_further_calls(tmp_path):
    client, _, stub = make(tmp_path, StubClient(refuse=True))
    signed_in(client)
    body = {"connection": FORM["connection"]}
    first = client.post("/api/test-connection", json=body, headers=HEADERS)
    assert first.status_code == 409 and "40 minutes" in first.json()["error"]
    second = client.post("/api/test-connection", json=body, headers=HEADERS)
    assert second.status_code == 409
    assert stub.calls == ["version"]  # Heretto wasn't asked again
    other = {"connection": {**FORM["connection"], "token": "a-new-one"}}
    client.post("/api/test-connection", json=other, headers=HEADERS)
    assert stub.calls == ["version", "version"]  # a new token may be tried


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
    with pytest.raises(ValueError, match="isn't plain JSON"):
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


async def session_for(http, url):
    base, secret = url.split("/#k=")
    started = await http.post(f"{base}/api/session", json={"k": secret})
    return base, {"X-Heretto-Session": started.json()["session"]}


async def test_serves_on_localhost_and_stops_when_idle(tmp_path):
    app = await settings_app.start(env_file=tmp_path / ".env", idle_seconds=1)
    try:
        assert app.url.startswith("http://127.0.0.1:") and "/#k=" in app.url
        async with httpx.AsyncClient() as http:
            base, headers = await session_for(http, app.url)
            assert (await http.get(f"{base}/api/state", headers=headers)).is_success
        await asyncio.wait_for(app.wait(), 10)
        assert app.closed
    finally:
        await app.stop()


async def test_done_stops_it(tmp_path):
    app = await settings_app.start(env_file=tmp_path / ".env", idle_seconds=2)
    try:
        async with httpx.AsyncClient() as http:
            base, headers = await session_for(http, app.url)
            done = await http.post(f"{base}/api/done", headers=headers)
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


# Security review fixes


@pytest.mark.parametrize(
    "place", ["master/docs/notes,master", "master/docs/a:b", "dev/x y"]
)
def test_places_that_settings_cant_hold_are_refused(place):
    with pytest.raises(PolicyError, match=r"can't|commas or colons"):
        settings_app.place_changes(
            [{"place": place, "level": "suggest", "create": False}],
            "read",
            custom=True,
        )


def test_places_round_trip_exactly():
    rows = [
        {"place": "staging", "level": "suggest", "create": True},
        {"place": "dev", "level": "edit", "create": False},
        {"place": "dev/docs/documents/drafts", "level": "comment", "create": False},
    ]
    changes = settings_app.place_changes(rows, "none", custom=True)
    back, elsewhere = settings_app.places_from({k: v for k, v in changes.items() if v})
    assert elsewhere == "none"
    assert {r["place"]: (r["level"], r["create"]) for r in back} == {
        r["place"]: (r["level"], r["create"]) for r in rows
    }


@pytest.mark.parametrize("value", ["1", "yes", "ON", "True", "t", "y"])
def test_booleans_read_as_the_server_reads_them(tmp_path, value):
    env_file = tmp_path / ".env"
    env_file.write_text(f"HERETTO_SUGGEST_ONLY={value}\n")
    assert settings_app.page_state(env_file)["options"]["suggest_only"] == "on"


def test_suggestions_only_with_ask_round_trips(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("HERETTO_SUGGEST_ONLY=true\nHERETTO_ASK=suggest_only_edits:ask\n")
    options = settings_app.page_state(env_file)["options"]
    assert options["suggest_only"] == "ask"
    changes = settings_app.option_changes(options)
    assert changes["HERETTO_SUGGEST_ONLY"] == "true"
    assert changes["HERETTO_ASK"] == "suggest_only_edits:ask"
    off = settings_app.option_changes({**options, "suggest_only": "off"})
    assert off["HERETTO_SUGGEST_ONLY"] is None and off["HERETTO_ASK"] is None


def test_asks_and_status_rules_round_trip(tmp_path):
    """Only what differs from the defaults is written; read is the
    protection setting."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "HERETTO_ASK=publish:allow,outside_places:ask\n"
        "HERETTO_STATUS_RULES=in_review:suggest,approved:ask\n"
        "HERETTO_PROTECT_STATUS=published\n"
        "HERETTO_ASK_STATUSES=approved\n"
    )
    options = settings_app.page_state(env_file)["options"]
    assert options["actions"]["publish"] == "allow"
    assert options["actions"]["resolve_suggestion"] == "ask"  # a default
    assert options["status_rules"] == {
        "in_review": "suggest",
        "approved": "ask",
        "published": "read",
    }
    changes = settings_app.option_changes(options)
    assert changes["HERETTO_ASK"] == "outside_places:ask,publish:allow"
    assert changes["HERETTO_STATUS_RULES"] == "approved:ask,in_review:suggest"
    assert changes["HERETTO_PROTECT_STATUS"] == "published"
    assert changes["HERETTO_ASK_STATUSES"] == "approved"


def test_bad_asks_from_the_page_are_refused():
    with pytest.raises(PolicyError, match="allow, ask or deny"):
        settings_app.option_changes({"actions": {"publish": "sometimes"}})
    with pytest.raises(PolicyError, match="status draft"):
        settings_app.option_changes({"status_rules": {"draft": "maybe"}})


def test_a_place_can_ask_before_creating():
    changes = settings_app.place_changes(
        [{"place": "dev", "level": "ask", "create": "ask"}], "read", custom=True
    )
    assert changes["HERETTO_WRITE_BRANCHES"] == "dev:ask?create"
    rows, _ = settings_app.places_from(changes)
    assert rows[0]["level"] == "ask" and rows[0]["create"] == "ask"


@pytest.mark.parametrize("access", ["read", "none"])
def test_places_dont_show_changes_that_are_switched_off(access):
    rows, _ = settings_app.places_from(
        {"HERETTO_ACCESS": access, "HERETTO_WRITE_BRANCHES": "dev,staging:suggest"}
    )
    assert {(r["level"], r["create"]) for r in rows} == {("view", False)}


def test_access_none_is_kept_when_nothing_changes_it():
    changes = settings_app.place_changes(
        [{"place": "dev", "level": "view", "create": False}],
        "read",
        custom=True,
        current_access="none",
    )
    assert changes["HERETTO_ACCESS"] == "none"


def test_a_partly_enabled_feature_is_shown_off_and_kept(tmp_path):
    env_file = tmp_path / ".env"
    partial = "get_publish_job,list_publishing_scenarios"
    env_file.write_text(f"HERETTO_ENABLE_TOOLS={partial}\n")
    assert (
        "publishing"
        not in settings_app.page_state(env_file)["options"]["beta_features"]
    )
    current = {"HERETTO_ENABLE_TOOLS": partial}
    kept = settings_app.option_changes(
        {"own_statuses": ["draft"], "beta_features": []}, current
    )
    assert kept["HERETTO_ENABLE_TOOLS"] == partial
    full = settings_app.option_changes(
        {"own_statuses": ["draft"], "beta_features": ["publishing"]}, current
    )
    assert "publish" in full["HERETTO_ENABLE_TOOLS"].split(",")
    current = {"HERETTO_ENABLE_TOOLS": full["HERETTO_ENABLE_TOOLS"]}
    off = settings_app.option_changes(
        {"own_statuses": ["draft"], "beta_features": []}, current
    )
    assert off["HERETTO_ENABLE_TOOLS"] is None


async def test_a_bad_agent_id_is_a_problem():
    problems = await settings_app.check_settings(
        {
            "HERETTO_ORG": "acme",
            "HERETTO_ACCOUNT": "bot@acme.com",
            "HERETTO_ACCESS": "write",
            "HERETTO_AGENT_ID": "Claude Bot",
        }
    )
    assert problems and problems[0].field == "HERETTO_AGENT_ID"


async def test_writing_needs_the_accountable_person_and_says_where():
    values = {
        "HERETTO_ORG": "acme",
        "HERETTO_ACCOUNT": "bot@acme.com",
        "HERETTO_ACCESS": "write",
        "HERETTO_AGENT_ID": "claude-docs",
    }
    problems = await settings_app.check_settings(values)
    assert problems and problems[0].field == "HERETTO_ACCOUNTABLE_USER"
    same = {**values, "HERETTO_ACCOUNTABLE_USER": "Bot@acme.com"}
    problems = await settings_app.check_settings(same)
    assert "agent's own account" in problems[0].message
    ok = {**values, "HERETTO_ACCOUNTABLE_USER": "jane@acme.com"}
    assert await settings_app.check_settings(ok) == []


def test_a_relative_env_file_is_refused(monkeypatch):
    monkeypatch.setenv("HERETTO_ENV_FILE", "settings.env")
    with pytest.raises(settings_app.ConfigError, match="absolute path"):
        settings_app.env_file_path()


def test_save_takes_the_connection_from_the_environment(
    tmp_path, keychain, monkeypatch
):
    monkeypatch.setenv("HERETTO_ORG", "acme")
    monkeypatch.setenv("HERETTO_ACCOUNT", "bot@acme.com")
    monkeypatch.setenv("HERETTO_ACCOUNTABLE_USER", "jane@acme.com")  # the form's
    client, env_file, _ = make(tmp_path)
    signed_in(client)
    form = {**FORM, "connection": {"token": "new-token"}}
    result = client.post("/api/save", json={"form": form}, headers=HEADERS).json()
    assert result["ok"], result
    assert "new-token" in keychain.entries.values()
    assert "HERETTO_ORG" not in envfile.read(env_file)


def test_no_token_is_stored_when_the_file_cant_be_written(
    tmp_path, keychain, monkeypatch
):
    client, env_file, _ = make(tmp_path)

    def unwritable(*args, **kwargs):
        raise ValueError("The settings file wouldn't read back as intended")

    monkeypatch.setattr(settings_app.envfile, "render", unwritable)
    signed_in(client)
    response = client.post("/api/save", json={"form": FORM}, headers=HEADERS)
    assert response.status_code == 422
    assert "new-token" not in keychain.entries.values()


@pytest.mark.skipif(os.name == "nt", reason="file modes and symlinks")
def test_connect_desktop_keeps_mode_follows_symlinks_and_never_reuses_a_backup(
    tmp_path,
):
    import stat

    real = tmp_path / "real.json"
    real.write_text(json.dumps({"mcpServers": {}, "secret": "keep"}))
    os.chmod(real, 0o600)
    link = tmp_path / "claude_desktop_config.json"
    link.symlink_to(real)
    first = settings_app.connect_desktop(tmp_path / ".env", link)
    second = settings_app.connect_desktop(tmp_path / ".env", link)
    assert link.is_symlink()
    assert stat.S_IMODE(real.stat().st_mode) == 0o600
    assert "heretto-ccms" in json.loads(real.read_text())["mcpServers"]
    third = settings_app.connect_desktop(tmp_path / ".env", link)
    assert len({first["backup"], second["backup"], third["backup"]}) == 3
    assert stat.S_IMODE(os.stat(third["backup"]).st_mode) == 0o600
    # The first backup (the file before Heretto CCMS was added) and the newest
    # stay; those between go: they can hold other apps' secrets.
    assert Path(first["backup"]).exists() and Path(third["backup"]).exists()
    assert not Path(second["backup"]).exists()


def test_only_this_pages_own_backups_are_removed(tmp_path):
    config = tmp_path / "claude_desktop_config.json"
    config.write_text("{}")
    theirs = [
        tmp_path / "claude_desktop_config.json.bak",
        tmp_path / "claude_desktop_config.json.20260101-000000-000000.bak.keep",
        tmp_path / "other.json.20260101-000000-000000.bak",
        # Not ASCII digits: not a name this page gives.
        tmp_path
        / "claude_desktop_config.json.\u0660\u0660\u0660\u0660\u0660\u0660\u0660\u0660-\u0660\u0660\u0660\u0660\u0660\u0660-\u0660\u0660\u0660\u0660\u0660\u0660.bak",
    ]
    for f in theirs:
        f.write_text("x")
    settings_app.connect_desktop(tmp_path / ".env", config)
    settings_app.connect_desktop(tmp_path / ".env", config)
    assert all(f.exists() for f in theirs)
    settings_app.connect_desktop(tmp_path / ".env", config)
    ours = list(tmp_path.glob("claude_desktop_config.json.2*.bak"))
    assert len(ours) == 2  # the first and the newest


def test_this_installs_command_comes_before_path(tmp_path, monkeypatch):
    python = tmp_path / "bin" / "python"
    python.parent.mkdir()
    python.write_text("")
    command = python.parent / (
        "heretto-ccms-mcp.exe" if os.name == "nt" else "heretto-ccms-mcp"
    )
    command.write_text("")
    monkeypatch.setattr(settings_app.sys, "executable", str(python))
    monkeypatch.setattr(settings_app.shutil, "which", lambda name: "/elsewhere/x")
    assert settings_app._executable() == str(command)


# configure --env-file


def test_configure_edits_the_file_it_is_given(tmp_path, monkeypatch):
    """A client whose server reads HERETTO_ENV_FILE needs the page to edit that
    file; --env-file names it on any shell (PowerShell has no VAR=x cmd)."""
    from heretto_ccms_mcp import settings_app

    # configure sets the variable for the page; restore it after the test.
    monkeypatch.setenv("HERETTO_ENV_FILE", "/unused")
    monkeypatch.delenv("HERETTO_ENV_FILE")
    seen = []

    class Done:
        url = "http://127.0.0.1:1/#k=x"

        async def wait(self):
            seen.append(settings_app.env_file_path())

    async def start():
        return Done()

    monkeypatch.setattr(settings_app, "start", start)
    target = tmp_path / "team.env"
    printed = []
    assert (
        settings_app.main(
            ["--env-file", str(target)],
            out=printed.append,
            open_browser=lambda url: None,
        )
        == 0
    )
    assert seen == [target]
    assert any("team.env" in line for line in printed)


def configure(monkeypatch, argv, tty):
    """What configure prints, with stdout a terminal or not."""
    from heretto_ccms_mcp import settings_app

    class Done:
        url = "http://127.0.0.1:1/#k=one-time-secret"

        async def wait(self):
            pass

    async def start():
        return Done()

    monkeypatch.setattr(settings_app, "start", start)
    monkeypatch.setattr(settings_app.sys.stdout, "isatty", lambda: tty)
    printed = []
    opened = []
    assert settings_app.main(argv, out=printed.append, open_browser=opened.append) == 0
    assert opened == [Done.url]
    return "\n".join(printed)


def test_configure_prints_the_address_in_a_terminal(monkeypatch):
    assert "#k=one-time-secret" in configure(monkeypatch, [], tty=True)


def test_configure_keeps_the_address_out_of_logs(monkeypatch):
    """Security review L5: the one-time address is a sign-in to the page.
    When output goes to a file or another program, it isn't printed."""
    printed = configure(monkeypatch, [], tty=False)
    assert "one-time-secret" not in printed
    assert "Opened in your browser" in printed and "--print-url" in printed


def test_configure_print_url_prints_it_anyway(monkeypatch):
    assert "#k=one-time-secret" in configure(monkeypatch, ["--print-url"], tty=False)


def test_client_commands_run_the_program_found_on_path(tmp_path, monkeypatch):
    """Security review I1: the command ran "claude" or "codex" by bare name,
    looked up again when run; it now runs the program found when checked."""
    found = {"claude": "/opt/bin/claude", "codex": "/opt/bin/codex"}
    monkeypatch.setattr(settings_app.shutil, "which", found.get)
    clients = {c["id"]: c for c in settings_app.detect_clients(tmp_path / ".env")}
    assert clients["claude-code"]["command"][0] == "/opt/bin/claude"
    assert clients["codex"]["command"][0] == "/opt/bin/codex"


def test_configure_refuses_unknown_arguments(monkeypatch):
    from heretto_ccms_mcp import settings_app

    async def start():
        raise AssertionError("the page must not open")

    monkeypatch.setattr(settings_app, "start", start)
    with pytest.raises(SystemExit):
        settings_app.main(["--bogus"], out=lambda *_: None)


@pytest.mark.parametrize(
    "message, expected",
    [
        (
            "Profile 'Reviewer': HERETTO_SUGGEST_ONLY=false would turn off "
            "suggestions-only mode; your settings can only narrow a profile, never "
            "widen it",
            "The “Reviewer” setup doesn't allow this: it needs “Suggestions only” on.",
        ),
        (
            "Profile 'Researcher': HERETTO_ENABLE_TOOLS turns on add_topic_comment, "
            "which the profile doesn't; your settings can only narrow a profile, "
            "never widen it",
            "The “Researcher” setup doesn't allow this: it doesn't include the "
            "beta feature Whole-topic comments (experimental).",
        ),
        (
            "HERETTO_WRITE_BRANCHES allows edit on other people's content in dev, "
            "but profile 'Reviewer' doesn't: your settings can only narrow a "
            "profile, never widen it",
            "The “Reviewer” setup doesn't allow this: it doesn't allow the level "
            "Edit for other people's content in dev.",
        ),
        (
            "HERETTO_ACCOUNTABLE_USER is required for writing",
            "“Your Heretto username” is required for writing",
        ),
    ],
)
def test_problems_are_in_the_pages_words(message, expected):
    """A beta tester found the page's problems in the server's jargon
    (profiles, HERETTO_* names); they name the page's setups and labels."""
    text = settings_app.friendly(message)
    assert text.startswith(expected)
    assert "HERETTO_" not in text and "profile" not in text
    if "setup doesn't allow" in text:
        assert "can only narrow it" in text


# Other apps that read a JSON file of MCP servers


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home folder with the apps' settings folders, as after each has run."""
    monkeypatch.setattr(settings_app.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(settings_app.sys, "platform", "darwin")
    for folder in (
        ".cursor",
        ".codeium/windsurf",
        ".gemini",
        "Library/Application Support/Code/User",
    ):
        (tmp_path / folder).mkdir(parents=True)
    return tmp_path


@pytest.mark.parametrize(
    "app, file, key",
    [
        ("cursor", ".cursor/mcp.json", "mcpServers"),
        ("windsurf", ".codeium/windsurf/mcp_config.json", "mcpServers"),
        ("gemini", ".gemini/settings.json", "mcpServers"),
        ("vscode", "Library/Application Support/Code/User/mcp.json", "servers"),
    ],
)
def test_other_apps_are_connected_keeping_their_settings(home, app, file, key):
    path = home / file
    path.write_text(json.dumps({"theme": "dark", key: {"other": {"command": "x"}}}))
    env_file = home / ".heretto-ccms-mcp/.env"
    before = {c["id"]: c for c in settings_app.detect_clients(env_file)}[app]
    assert before["can_connect"] and not before["connected"]
    result = settings_app.connect_app(app, env_file)
    data = json.loads(path.read_text())
    assert data["theme"] == "dark" and data[key]["other"] == {"command": "x"}
    entry = data[key]["heretto-ccms"]
    assert entry["env"] == {"HERETTO_ENV_FILE": str(env_file)}
    # VS Code's own format names the transport.
    assert entry.get("type") == ("stdio" if app == "vscode" else None)
    assert result["backup"] and Path(result["backup"]).exists()
    after = {c["id"]: c for c in settings_app.detect_clients(env_file)}[app]
    assert after["connected"]


def test_an_app_file_with_comments_is_left_alone(home):
    path = home / "Library/Application Support/Code/User/mcp.json"
    text = '{\n  // my servers\n  "servers": {}\n}\n'
    path.write_text(text)
    with pytest.raises(ValueError, match="isn't plain JSON"):
        settings_app.connect_app("vscode", home / ".env")
    assert path.read_text() == text


def test_an_app_that_isnt_installed_gets_a_snippet(home):
    import shutil

    shutil.rmtree(home / ".cursor")
    cursor = {c["id"]: c for c in settings_app.detect_clients(home / ".env")}["cursor"]
    assert not cursor["can_connect"]
    assert json.loads(cursor["snippet"])["mcpServers"]["heretto-ccms"]["env"] == {
        "HERETTO_ENV_FILE": str(home / ".env")
    }
    with pytest.raises(ValueError, match="isn't installed"):
        settings_app.connect_app("cursor", home / ".env")
