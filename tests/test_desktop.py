"""The Claude Desktop extension: its settings form and launcher."""

import json
import os
import re
from pathlib import Path

import pytest

from heretto_ccms_mcp import __version__
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.desktop import FORM_VARIABLES, prepare_env

MANIFEST = Path(__file__).parent.parent / "desktop-extension" / "manifest.json"


def form(**values):
    """The environment Claude Desktop passes: every form variable, blank if unset."""
    env = {name: "" for name in FORM_VARIABLES}
    env.update(values)
    return env


def test_blank_form_fields_are_dropped():
    env = form(HERETTO_ORG="acme", HERETTO_ACCOUNT="bot@acme.com")
    prepare_env(env)
    assert env == {"HERETTO_ORG": "acme", "HERETTO_ACCOUNT": "bot@acme.com"}


def test_unfilled_placeholders_are_dropped():
    env = form(HERETTO_BASE_URL="${user_config.base_url}")
    prepare_env(env)
    assert "HERETTO_BASE_URL" not in env


def test_blank_values_outside_the_form_are_left_for_the_server_to_refuse():
    env = form(HERETTO_DENY_OPERATIONS="")
    prepare_env(env)
    assert env == {"HERETTO_DENY_OPERATIONS": ""}


def test_the_settings_file_decides_changes():
    """The form only connects; the settings page writes the settings file."""
    assert prepare_env(form(HERETTO_ORG="acme")) == "file"


def test_a_team_build_lets_its_profile_decide():
    env = form(DESKTOP_ALLOW_CHANGES="true", HERETTO_WRITE_BRANCHES="dev:suggest")
    assert prepare_env(env) == "write"
    assert env == {"HERETTO_WRITE_BRANCHES": "dev:suggest"}


# The form wins over the user's settings file (~/.heretto-ccms-mcp/.env).


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    """Start as the extension does: the form's environment, a settings file,
    and the launcher's access switch."""
    from heretto_ccms_mcp import config

    def start(env_file: str, policy: str | None = None, **values):
        for name in [n for n in os.environ if n.startswith("HERETTO_")]:
            monkeypatch.delenv(name)
        if policy is not None:
            (tmp_path / "policy.toml").write_text(policy)
            env_file += f"HERETTO_POLICY_FILE={tmp_path / 'policy.toml'}\n"
        (tmp_path / ".env").write_text(env_file)
        env = form(
            HERETTO_ORG="acme", HERETTO_ACCOUNT="bot@acme.com", HERETTO_API_TOKEN="t"
        )
        env.update(values)
        access = prepare_env(env)
        for name, value in env.items():
            monkeypatch.setenv(name, value)
        monkeypatch.setenv("HERETTO_ENV_FILE", str(tmp_path / ".env"))
        monkeypatch.setattr(config, "desktop_access", access)
        return config.policy_config(config.get_settings())

    return start


GRANTS_WRITES = "HERETTO_ACCESS=write\nHERETTO_AGENT_ID=bot\n"
WRITE_POLICY = 'version = 1\naccess = "write"\ndefault_access = "write"\n'


def test_read_only_until_the_settings_file_allows_changes(desktop):
    assert desktop("").access == "read"
    assert desktop(GRANTS_WRITES).access == "write"


def test_the_settings_files_levels_apply(desktop):
    config = desktop(GRANTS_WRITES + "HERETTO_WRITE_BRANCHES=dev:suggest\n")
    assert config.access == "write"
    assert [(s.branch, s.level, s.create) for s in config.scope] == [
        ("dev", "suggest", False)
    ]


def test_a_policy_file_is_followed(desktop):
    assert desktop("", 'version = 1\naccess = "read"\n').access == "read"
    assert desktop("", WRITE_POLICY).access == "write"


def test_without_the_extension_nothing_changes(monkeypatch, settings):
    from heretto_ccms_mcp import config

    assert config.desktop_access is None
    settings.heretto_access = "write"
    assert config.policy_config(settings).access == "write"


def manifest():
    return json.loads(MANIFEST.read_text())


def test_the_form_only_connects():
    data = manifest()
    assert set(data["user_config"]) == {
        "org",
        "base_url",
        "account",
        "api_token",
        "accountable_user",
    }
    assert data["user_config"]["accountable_user"]["required"] is True
    env = data["server"]["mcp_config"]["env"]
    assert set(env) == {
        "HERETTO_ORG",
        "HERETTO_BASE_URL",
        "HERETTO_ACCOUNT",
        "HERETTO_API_TOKEN",
        "HERETTO_ACCOUNTABLE_USER",
    }
    assert set(env) <= set(FORM_VARIABLES)


def test_manifest_variables_are_real_settings():
    fields = {
        f"HERETTO_{name[len('heretto_') :].upper()}" for name in Settings.model_fields
    }
    for name in manifest()["server"]["mcp_config"]["env"]:
        assert name.startswith("DESKTOP_") or name in fields, name


def test_manifest_references_only_form_fields():
    data = manifest()
    used = re.findall(r"\$\{user_config\.(\w+)\}", json.dumps(data["server"]))
    assert set(used) == set(data["user_config"])


def test_manifest_version_matches_the_package():
    assert manifest()["version"] == __version__


@pytest.mark.parametrize("field", ["api_token"])
def test_secrets_are_masked(field):
    assert manifest()["user_config"][field]["sensitive"] is True


def test_form_text():
    data = manifest()
    assert "never your own" in data["user_config"]["account"]["description"]
    assert "open Heretto settings" in data["long_description"]


def _build_script():
    import importlib.util

    path = Path(__file__).resolve().parent.parent / "desktop-extension" / "build.py"
    spec = importlib.util.spec_from_file_location("mcpb_build", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_build_version_without_changing_the_package():
    """Claude Desktop doesn't replace an extension with one of the same
    version, so every team build needs its own; the MCP server's version
    stays the release's."""
    build = _build_script()
    assert build.build_version(None, "1.0.0") == "1.0.0"
    assert build.build_version("1.0.3", "1.0.0") == "1.0.3"
    with pytest.raises(SystemExit, match="plain version"):
        build.build_version("1.0.1-acme.2", "1.0.0")  # sorts below 1.0.1
    with pytest.raises(SystemExit, match="lower"):
        build.build_version("0.9.0", "1.0.0")
    with pytest.raises(SystemExit, match="version"):
        build.build_version("one", "1.0.0")
