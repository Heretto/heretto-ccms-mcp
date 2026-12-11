"""Configuration profiles (profile.py): a named setup that the user's own
settings may narrow, never widen."""

import importlib.util
import json
import os
import tomllib
from pathlib import Path

import pytest

from heretto_ccms_mcp import config as config_module
from heretto_ccms_mcp import server as server_module
from heretto_ccms_mcp.config import (
    ConfigError,
    narrowing_config,
    policy_config,
    read_settings,
)
from heretto_ccms_mcp.desktop import prepare_env
from heretto_ccms_mcp.policy import (
    Access,
    PolicyError,
    build_policy,
    intersect,
)
from heretto_ccms_mcp.profile import (
    BUILT_IN,
    built_in_names,
    check_narrows,
    find_profile,
    parse_profile,
    read_profile,
)
from heretto_ccms_mcp.workflow import build_workflow_settings

from .test_server import fresh_server  # noqa: F401

ROOT = Path(__file__).parent.parent
REVIEW_TOOLS = {
    "analyze_impact",
    "suspend_work",
    "suggest_change",
    "add_comment",
    "reply_to_comment",
    "set_comment_status",
    "card_suggestions",
    "add_draft_comment",
    "resolve_draft_comment",
}


@pytest.fixture
def start(monkeypatch, tmp_path):
    """Read settings as the server does, from the given HERETTO_* values."""

    def read(**values):
        for name in [n for n in os.environ if n.startswith("HERETTO_")]:
            monkeypatch.delenv(name)
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.setenv("HERETTO_ORG", "acme")
        monkeypatch.setenv("HERETTO_USER", "bot@acme.com")
        monkeypatch.setenv("HERETTO_API_TOKEN", "t")
        monkeypatch.setenv("HERETTO_STATE_DIR", str(tmp_path / "state"))
        for name, value in values.items():
            monkeypatch.setenv(f"HERETTO_{name.upper()}", value)
        return read_settings()

    return read


async def effective(settings):
    """The policy the server would enforce, as in server.initialize."""

    async def resolve(folder):
        return f"/db/organizations/acme/repositories/dev/docs/documents/{folder}"

    policy = await build_policy(policy_config(settings), "acme", resolve)
    narrowing = narrowing_config(settings)
    if narrowing is not None:
        own = await build_policy(narrowing, "acme", resolve)
        check_narrows(policy, settings, "acme")
        policy = intersect(policy, own)
    return policy


def write_profile(tmp_path, text, name="p.toml"):
    path = tmp_path / name
    path.write_text(text)
    return path


# The profile format


def parse(text):
    return parse_profile(tomllib.loads(text), "test")


def test_minimal_profile():
    profile = parse('name = "Acme"')
    assert profile.name == "Acme" and profile.settings == {}
    assert profile.policy_config().access == "read"


@pytest.mark.parametrize(
    "text, message",
    [
        ("description = 'x'", "needs a name"),
        ("name = 'A'\nsetting = {}", r"unknown key\(s\) \['setting'\]; valid"),
        (
            "name = 'A'\n[settings]\nacess = 'write'",
            "unknown setting 'acess'; valid: org",
        ),
        ("name = 'A'\n[settings]\naccount = 'x'", "each person's own"),
        ("name = 'A'\n[settings]\napi_token = 'x'", "each person's own"),
        ("name = 'A'\n[settings]\naccountable_user = 'x'", "each person's own"),
        ("name = 'A'\n[settings]\npolicy_file = '/p'", r"\[policy\] table"),
        ("name = 'A'\n[settings]\nsuggest_only = 'yes'", "true or false"),
        ("name = 'A'\n[settings]\nenable_tools = []", "non-empty list"),
        ("name = 'A'\n[settings]\nwrite_paths = ' '", "is empty"),
        ("name = 'A'\n[settings]\naccess = 'admin'", "access"),
        ("name = 'A'\nneeds = ['folder']", "unknown setting 'folder'"),
        (
            "name = 'A'\nneeds = ['write_paths']\n[settings]\nwrite_paths = 'a/b'",
            "both needed and set",
        ),
        (
            "name = 'A'\n[settings]\naccess = 'write'\n[policy]\naccess = 'write'",
            r"\[policy\] can't be combined with settings access",
        ),
        ("name = 'A'\n[policy]\nacess = 'write'", "invalid"),
    ],
)
def test_invalid_profiles_are_refused(text, message):
    with pytest.raises(PolicyError, match=message):
        parse(text)


def test_lists_and_policy_table():
    profile = parse(
        "name = 'A'\n[settings]\nenable_tools = ['suggest_change', 'add_comment']\n"
        "publish_scenarios = [500009]\n"
        "[policy]\naccess = 'write'\ndefault_access = 'read'\n"
        "[[policy.scope]]\npath = 'dev/docs/documents/team'\naccess = 'write'\n"
    )
    assert profile.settings["enable_tools"] == "suggest_change,add_comment"
    assert profile.settings["publish_scenarios"] == "500009"
    assert profile.policy_config().scope[0].path == "dev/docs/documents/team"


# Built-in profiles


def test_the_five_built_in_profiles():
    assert built_in_names() == [
        "branch",
        "maintainer",
        "researcher",
        "reviewer",
        "sandbox",
    ]


@pytest.mark.parametrize(
    "name", ["branch", "maintainer", "researcher", "reviewer", "sandbox"]
)
def test_examples_match_the_built_in_profiles(name):
    example = read_profile(ROOT / "examples" / "profiles" / f"{name}.toml")
    built_in = read_profile(BUILT_IN / f"{name}.toml")
    assert (example.name, example.settings, example.needs) == (
        built_in.name,
        built_in.settings,
        built_in.needs,
    )


@pytest.mark.parametrize(
    "name", ["branch", "maintainer", "researcher", "reviewer", "sandbox"]
)
def test_built_in_tool_names_are_real(name):
    known = {t.name for t in server_module.TOOLS}
    assert find_profile(name, "/tmp").tools("enable_tools") <= known


async def test_researcher(start):
    settings = start(profile="researcher")
    policy = await effective(settings)
    assert policy.access == Access.READ
    assert not policy.possible("open_commit")
    assert settings.heretto_enable_tools is None  # analyze_impact isn't beta


async def test_reviewer(start):
    settings = start(profile="reviewer", agent_id="bot")
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs")) == Access.WRITE
    workflow = build_workflow_settings(policy_config(settings))
    assert workflow.suggest_only is True
    assert settings.heretto_enable_tools is None  # the review tools aren't beta
    assert settings.heretto_disable_tools == "resolve_suggestion"


async def test_sandbox_needs_folders(start):
    with pytest.raises(PolicyError, match="needs HERETTO_WRITE_PATHS"):
        start(profile="sandbox")
    settings = start(profile="sandbox", write_paths="dev/docs/documents/sandbox")
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs", "documents", "sandbox", "a")) == Access.WRITE
    assert policy.level_at(("dev", "docs", "documents", "other")) == Access.READ
    assert policy.level_at(("master",)) == Access.READ
    assert policy_config(settings).suggest_only is False


async def test_branch_needs_a_branch_and_guesses_no_status(start):
    with pytest.raises(PolicyError, match="needs HERETTO_WRITE_BRANCHES"):
        start(profile="branch")
    settings = start(profile="branch", write_branches="dev")
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs")) == Access.WRITE
    assert policy.level_at(("master", "docs")) == Access.READ
    # No status name is guessed: Heretto's own per-status rules apply, and
    # protection is the user's choice.
    assert build_workflow_settings(policy_config(settings)).protected == {}


async def test_branch_profile_narrowed_to_a_folder(start):
    # Branch plus a folder on it: changes only in that folder (2026-12-01).
    settings = start(
        profile="branch", write_branches="dev", write_paths="dev/docs/documents/guides"
    )
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs", "documents", "guides", "a")) == (
        Access.WRITE
    )
    assert policy.level_at(("dev", "docs", "documents", "other")) == Access.READ
    with pytest.raises(PolicyError, match="isn't on HERETTO_WRITE_BRANCHES"):
        await effective(
            start(
                profile="branch",
                write_branches="dev",
                write_paths="master/docs/documents/guides",
            )
        )


async def test_maintainer(start):
    settings = start(profile="maintainer")
    policy = await effective(settings)
    assert policy.level_at(None) == Access.WRITE
    assert policy_config(settings).protect == {}
    assert set(settings.heretto_enable_tools.split(",")) == server_module.BETA_TOOLS
    assert settings.publish_scenarios == []  # publishing needs scenarios too
    with_scenarios = start(profile="maintainer", publish_scenarios="500009")
    assert with_scenarios.publish_scenarios == [500009]


def test_no_profile_is_unchanged(start):
    settings = start()
    assert settings.profile is None
    assert narrowing_config(settings) is None
    assert policy_config(settings).access == "read"


# Choosing a profile


def test_profile_by_path(start, tmp_path):
    path = write_profile(tmp_path, "name = 'Acme'\n[settings]\naccess = 'write'\n")
    assert start(profile=str(path)).profile.name == "Acme"


def test_profile_by_name_in_the_state_folder(start, tmp_path):
    folder = tmp_path / "state" / "profiles"
    folder.mkdir(parents=True)
    write_profile(folder, "name = 'Team'", name="team.toml")
    assert start(profile="team").profile.name == "Team"


def test_built_in_names_win_over_the_state_folder(start, tmp_path):
    folder = tmp_path / "state" / "profiles"
    folder.mkdir(parents=True)
    write_profile(
        folder, "name = 'Mine'\n[settings]\naccess='write'", "researcher.toml"
    )
    assert start(profile="researcher").profile.name == "Researcher"


@pytest.mark.parametrize(
    "value, message",
    [
        ("nosuch", "No profile 'nosuch': built-in profiles are branch, maintainer"),
        ("relative/p.toml", "absolute path"),
        ("/nonexistent/p.toml", "absolute path"),
        ("Bad Name", "No profile .bad-name.: built-in profiles are"),
        ("bad!name", "isn.t a profile name"),
        (" ", "set but empty"),
    ],
)
def test_bad_selection(start, value, message):
    with pytest.raises((PolicyError, ConfigError), match=message):
        start(profile=value)


def test_unknown_profile_key_is_refused_at_startup(start, tmp_path):
    path = write_profile(tmp_path, "name = 'A'\n[settings]\nwrite_path = 'a/b'")
    with pytest.raises(PolicyError, match="unknown setting 'write_path'"):
        start(profile=str(path))


# Settings narrow a profile, never widen it


@pytest.mark.parametrize(
    "profile, values, message",
    [
        ("researcher", {"access": "write"}, "HERETTO_ACCESS=write would go beyond"),
        ("reviewer", {"suggest_only": "false"}, "would turn off suggestions-only"),
        ("reviewer", {"enable_tools": "publish"}, "turns on publish"),
        (
            "researcher",
            {"enable_tools": "add_topic_comment"},
            "turns on add_topic_comment",
        ),
        (
            "reviewer",
            {"policy_file": "/p.toml"},
            "can't be combined with HERETTO_PROFILE",
        ),
    ],
)
def test_widening_is_refused(start, tmp_path, profile, values, message):
    if "policy_file" in values:
        values["policy_file"] = str(write_profile(tmp_path, "version = 1", "p.toml"))
    with pytest.raises(PolicyError, match=message) as refused:
        start(profile=profile, **values)
    assert "can only narrow" in str(refused.value) or "carries its own" in str(
        refused.value
    )


def test_a_profile_without_beta_tools_allows_none(start, tmp_path):
    path = write_profile(tmp_path, "name = 'A'\n[settings]\naccess = 'write'")
    with pytest.raises(PolicyError, match="turns on analyze_impact"):
        start(profile=str(path), enable_tools="analyze_impact")


async def test_write_paths_outside_the_profile_are_refused(start, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'Team'\n[policy]\naccess = 'write'\n"
        "[[policy.scope]]\npath = 'dev/docs/documents/team'\naccess = 'write'\n",
    )
    settings = start(profile=str(path), write_paths="dev/docs/documents/other")
    with pytest.raises(
        PolicyError,
        match="HERETTO_WRITE_PATHS allows changes in dev/docs/documents/other",
    ):
        await effective(settings)


async def test_read_paths_outside_the_profile_are_refused(start, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'Team'\n[policy]\naccess = 'read'\ndefault_access = 'none'\n"
        "[[policy.scope]]\nbranch = 'dev'\naccess = 'read'\n",
    )
    settings = start(profile=str(path), read_branches="master")
    with pytest.raises(
        PolicyError, match="HERETTO_READ_BRANCHES allows reading in master"
    ):
        await effective(settings)


async def test_write_paths_inside_the_profile_narrow_it(start, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'Team'\n[policy]\naccess = 'write'\n"
        "[[policy.scope]]\npath = 'dev/docs/documents/team'\naccess = 'write'\n",
    )
    settings = start(profile=str(path), write_paths="dev/docs/documents/team/a")
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs", "documents", "team", "a")) == Access.WRITE
    assert policy.level_at(("dev", "docs", "documents", "team", "b")) == Access.READ


async def test_narrower_access_applies(start):
    settings = start(profile="maintainer", access="read")
    assert (await effective(settings)).access == Access.READ


async def test_denied_operations_add(start):
    settings = start(profile="maintainer", deny_operations="create_folder")
    policy = await effective(settings)
    assert not policy.possible("create_folder")
    assert policy.possible("create_document")


def test_suggest_only_can_be_turned_on(start):
    settings = start(profile="maintainer", suggest_only="true")
    assert policy_config(settings).suggest_only is True


def test_protection_and_disabled_tools_add(start):
    settings = start(
        profile="maintainer", protect_status="approved", disable_tools="publish"
    )
    assert policy_config(settings).protect == {"status": ["approved"]}
    assert settings.heretto_disable_tools == "publish"
    enabled, disabled = server_module.check_tool_switches(settings)
    assert "publish" in disabled


def test_enable_tools_can_narrow(start):
    settings = start(profile="maintainer", enable_tools="publish")
    assert settings.heretto_enable_tools == "publish"
    with pytest.raises(PolicyError, match="adds add_comment"):
        start(profile="maintainer", enable_tools="publish,add_comment")


def test_publish_scenarios_ceiling(start, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'P'\n[settings]\naccess='write'\npublish_scenarios = [1, 2]",
    )
    assert start(profile=str(path)).publish_scenarios == [1, 2]
    assert start(profile=str(path), publish_scenarios="2").publish_scenarios == [2]
    with pytest.raises(PolicyError, match="adds 3"):
        start(profile=str(path), publish_scenarios="3")


def test_upload_dirs_ceiling(start, tmp_path):
    (tmp_path / "up" / "sub").mkdir(parents=True)
    (tmp_path / "other").mkdir()
    path = write_profile(
        tmp_path, f"name = 'U'\n[settings]\nupload_dirs = '{tmp_path / 'up'}'"
    )
    assert start(profile=str(path)).upload_dirs == [(tmp_path / "up").resolve()]
    narrowed = start(profile=str(path), upload_dirs=str(tmp_path / "up" / "sub"))
    assert narrowed.upload_dirs == [(tmp_path / "up" / "sub").resolve()]
    with pytest.raises(PolicyError, match="HERETTO_UPLOAD_DIRS adds"):
        start(profile=str(path), upload_dirs=str(tmp_path / "other"))


def test_values_are_defaults_the_settings_replace(start, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'V'\n[settings]\norg = 'other'\nagent_id = 'team-bot'\n"
        "when_locked = 'wait'\naccess = 'write'",
    )
    settings = start(profile=str(path))
    assert settings.heretto_org == "acme"  # given by the settings
    assert settings.heretto_agent_id == "team-bot"
    assert policy_config(settings).locking.when_locked == "wait"
    settings = start(profile=str(path), agent_id="me", when_locked="skip")
    assert settings.heretto_agent_id == "me"
    assert policy_config(settings).locking.when_locked == "skip"


def test_profile_values_are_validated(start, tmp_path):
    path = write_profile(tmp_path, "name = 'V'\n[settings]\nbase_url = 'http://x'")
    with pytest.raises(ConfigError, match="https"):
        start(profile=str(path))


def test_desktop_allow_changes_off_is_read_only_under_a_profile(start, monkeypatch):
    monkeypatch.setattr(config_module, "desktop_access", "read")
    settings = start(profile="sandbox")  # needs no folder when read only
    assert policy_config(settings).access == "read"


def test_connection_names_the_profile(server, settings, start, monkeypatch):
    chosen = start(profile="reviewer", agent_id="bot")
    monkeypatch.setattr(server_module.here, "settings", chosen)
    assert server_module.connection()["profile"] == "Reviewer"
    monkeypatch.setattr(server_module.here, "settings", settings)
    assert server_module.connection()["profile"] is None


# The Desktop extension


def form(**values):
    from heretto_ccms_mcp.desktop import FORM_VARIABLES

    env = {name: "" for name in FORM_VARIABLES}
    env.update(values)
    return env


def test_a_team_build_passes_its_profile():
    env = form(HERETTO_PROFILE="/ext/profile.toml", DESKTOP_ALLOW_CHANGES="true")
    assert prepare_env(env) == "write"
    assert env == {"HERETTO_PROFILE": "/ext/profile.toml"}


# Building an extension for a profile


def build_module():
    spec = importlib.util.spec_from_file_location(
        "build", ROOT / "desktop-extension" / "build.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def base_manifest():
    return json.loads((ROOT / "desktop-extension" / "manifest.json").read_text())


def test_build_for_the_reviewer_profile():
    build = build_module()
    profile = read_profile(BUILT_IN / "reviewer.toml")
    m = build.profile_manifest(base_manifest(), profile, "Heretto CCMS (Acme)")
    assert m["display_name"] == "Heretto CCMS (Acme)"
    assert m["name"] == "heretto-ccms-reviewer"
    assert m["description"] == profile.description
    assert m["long_description"].startswith("Set up as 'Reviewer': ")
    env = m["server"]["mcp_config"]["env"]
    assert env["HERETTO_PROFILE"] == "${__dirname}/profile.toml"
    assert env["DESKTOP_ALLOW_CHANGES"] == "true"
    # The form only connects: the settings page does the rest.
    assert set(m["user_config"]) == {
        "org",
        "base_url",
        "user",
        "agent_account",
        "api_token",
    }
    # Every variable refers to a field that's still there.
    for value in env.values():
        if "user_config." in value:
            assert value.split("user_config.")[1].rstrip("}") in m["user_config"]


def test_build_for_a_profile_that_needs_a_folder():
    build = build_module()
    m = build.profile_manifest(base_manifest(), read_profile(BUILT_IN / "sandbox.toml"))
    assert m["display_name"] == "Heretto CCMS (Sandbox)"
    field = m["user_config"]["write_paths"]
    assert field["required"] is True and field["title"] == "Folders Claude may change"
    env = m["server"]["mcp_config"]["env"]
    assert env["HERETTO_WRITE_PATHS"] == "${user_config.write_paths}"
    assert "write_branches" not in m["user_config"]
    assert "HERETTO_WRITE_BRANCHES" not in m["server"]["mcp_config"]["env"]


def test_build_for_a_read_only_profile_asks_only_for_credentials():
    build = build_module()
    m = build.profile_manifest(
        base_manifest(), read_profile(BUILT_IN / "researcher.toml")
    )
    assert set(m["user_config"]) == {
        "org",
        "base_url",
        "user",
        "agent_account",
        "api_token",
    }


def test_build_for_a_profile_that_names_the_instance(tmp_path):
    build = build_module()
    path = write_profile(
        tmp_path,
        "name = 'Acme Reviewers'\n[settings]\norg = 'acme'\nsuggest_only = true\naccess='write'",
    )
    m = build.profile_manifest(base_manifest(), read_profile(path))
    assert m["name"] == "heretto-ccms-acme-reviewers"
    assert "org" not in m["user_config"]
    assert "HERETTO_ORG" not in m["server"]["mcp_config"]["env"]


def test_build_without_a_profile_is_unchanged():
    build = build_module()
    with pytest.raises(SystemExit):
        build.main(["--name", "x"])  # --name needs --profile


async def test_read_limits_alone_limit_changes_too(start):
    settings = start(profile="maintainer", read_branches="dev")
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs")) == Access.WRITE
    assert policy.level_at(("master", "docs")) == Access.NONE


async def test_read_and_write_limits(start):
    settings = start(
        profile="maintainer", read_branches="dev", write_paths="dev/docs/documents/a"
    )
    policy = await effective(settings)
    assert policy.level_at(("dev", "docs", "documents", "a")) == Access.WRITE
    assert policy.level_at(("dev", "docs", "documents", "b")) == Access.READ
    assert policy.level_at(("master",)) == Access.NONE


# Starting the server with a profile


@pytest.fixture
def profile_server(fresh_server, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERETTO_ENV_FILE", "")
    monkeypatch.setattr(server_module, "get_settings", read_settings)
    return fresh_server


async def test_server_starts_with_the_reviewer_profile(profile_server, monkeypatch):
    monkeypatch.setenv("HERETTO_PROFILE", "reviewer")
    await profile_server.initialize()
    try:
        assert profile_server.here.manager.settings.suggest_only is True
        assert profile_server.here.client.policy.possible("update_document_content")
        assert profile_server.connection()["profile"] == "Reviewer"
        assert profile_server.connection()["suggest_only"] is True
    finally:
        await profile_server.here.client.aclose()


async def test_server_narrows_a_profile(profile_server, monkeypatch):
    monkeypatch.setenv("HERETTO_PROFILE", "sandbox")
    monkeypatch.setenv("HERETTO_WRITE_PATHS", "dev/docs/documents/sandbox")
    await profile_server.initialize()
    try:
        policy = profile_server.here.client.policy
        assert policy.check(
            "update_metadata", ("dev", "docs", "documents", "sandbox", "a")
        ).allowed
        assert not policy.check("update_metadata", ("main", "docs")).allowed
    finally:
        await profile_server.here.client.aclose()


async def test_server_refuses_to_widen_a_profile(profile_server, monkeypatch, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'Team'\n[policy]\naccess = 'write'\n"
        "[[policy.scope]]\nbranch = 'dev'\naccess = 'write'\n",
    )
    monkeypatch.setenv("HERETTO_PROFILE", str(path))
    monkeypatch.setenv("HERETTO_WRITE_BRANCHES", "main")
    with pytest.raises(PolicyError, match="only narrow"):
        await profile_server.initialize()
    assert profile_server.here.client is None


@pytest.mark.parametrize(
    "typed,name",
    [
        ("Reviewer", "reviewer"),
        ("  reviewer ", "reviewer"),
        ("Trusted maintainer", "maintainer"),
        ("Sandbox Author", "sandbox"),
        ("branch author", "branch"),
        ("RESEARCHER", "researcher"),
    ],
)
def test_setup_names_are_forgiving(typed, name, tmp_path):
    # The Claude Desktop form has no dropdowns, so names are typed by hand.
    from heretto_ccms_mcp.profile import find_profile

    assert find_profile(typed, str(tmp_path)).source == name


# Places with levels under a profile


async def test_a_place_with_a_level_narrows_a_profile(start):
    settings = start(profile="branch", write_branches="dev:suggest")
    policy = await effective(settings)
    assert policy.others_level_at(("dev", "docs")) == "suggest"
    assert not policy.may_create_at(("dev", "docs"))


async def test_a_place_cant_raise_a_profiles_level(start, tmp_path):
    path = write_profile(
        tmp_path,
        "name = 'P'\n[settings]\naccess = 'write'\nwrite_branches = 'dev:comment'",
    )
    with pytest.raises(PolicyError, match="suggest on other people's content"):
        await effective(start(profile=str(path), write_branches="dev:suggest"))
    with pytest.raises(PolicyError, match="creating content"):
        await effective(start(profile=str(path), write_branches="dev:comment+create"))
    policy = await effective(start(profile=str(path), write_branches="dev:view"))
    assert policy.others_level_at(("dev", "x")) == "view"


def test_own_statuses_are_free_unless_the_profile_names_them(start, tmp_path):
    """The built-in profiles don't choose Claude's own statuses (draft is only
    a default, and many organizations have no such status), so settings may
    name any; a profile that names them limits them."""
    settings = start(
        profile="sandbox", write_paths="dev/docs", own_statuses="in_progress,in_review"
    )
    assert sorted(policy_config(settings).own_statuses) == ["in_progress", "in_review"]
    path = write_profile(
        tmp_path, "name = 'Team'\n[settings]\naccess = 'write'\nown_statuses = 'wip'"
    )
    with pytest.raises(PolicyError, match="HERETTO_OWN_STATUSES adds in_progress"):
        policy_config(start(profile=str(path), own_statuses="in_progress"))
    narrowed = policy_config(start(profile=str(path), own_statuses="WIP"))
    assert narrowed.own_statuses == ["WIP"]
