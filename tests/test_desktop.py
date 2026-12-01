"""The Claude Desktop extension: its settings form and launcher."""

import json
import os
import re
from pathlib import Path

import pytest

from heretto_ccms_mcp import __version__
from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.desktop import FORM_VARIABLES, prepare_env
from heretto_ccms_mcp.server import BETA_TOOLS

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
    env = form(HERETTO_STYLE_GUIDE="${user_config.style_guide}")
    prepare_env(env)
    assert "HERETTO_STYLE_GUIDE" not in env


def test_blank_values_outside_the_form_are_left_for_the_server_to_refuse():
    env = form(HERETTO_DENY_OPERATIONS="")
    prepare_env(env)
    assert env == {"HERETTO_DENY_OPERATIONS": ""}


def test_read_only_unless_changes_are_allowed():
    env = form(
        DESKTOP_ALLOW_CHANGES="false",
        HERETTO_WRITE_PATHS="dev/docs/documents/sandbox",
        HERETTO_AGENT_ID="claude-desktop",
    )
    assert prepare_env(env) == "read"
    assert env == {}


def test_allowing_changes_turns_on_writing():
    env = form(
        DESKTOP_ALLOW_CHANGES="true",
        HERETTO_WRITE_PATHS="dev/docs/documents/sandbox",
        HERETTO_AGENT_ID="claude-desktop",
    )
    assert prepare_env(env) == "write"
    assert env == {
        "HERETTO_WRITE_PATHS": "dev/docs/documents/sandbox",
        "HERETTO_AGENT_ID": "claude-desktop",
    }


def test_suggestions_only_switch():
    env = form(DESKTOP_ALLOW_CHANGES="true", DESKTOP_SUGGEST_ONLY="true")
    prepare_env(env)
    assert env == {"HERETTO_SUGGEST_ONLY": "true"}
    env = form(DESKTOP_ALLOW_CHANGES="true", DESKTOP_SUGGEST_ONLY="false")
    prepare_env(env)
    assert env == {}  # off leaves it to the settings file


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


@pytest.mark.parametrize("policy", [None, WRITE_POLICY])
def test_allow_changes_off_is_read_only_whatever_the_settings_file_says(
    desktop, policy
):
    config = desktop(
        GRANTS_WRITES if policy is None else "", policy, DESKTOP_ALLOW_CHANGES="false"
    )
    assert config.access == "read"


def test_allow_changes_on_wins_over_the_settings_files_access(desktop):
    config = desktop(
        "HERETTO_ACCESS=read\nHERETTO_WRITE_PATHS=dev/docs/documents/x\n",
        DESKTOP_ALLOW_CHANGES="true",
    )
    assert config.access == "write"
    assert [s.path for s in config.scope] == ["dev/docs/documents/x"]


def test_allow_changes_on_with_a_policy_file_follows_the_file(desktop):
    """It used to stop the server: HERETTO_ACCESS=write can't be combined
    with a policy file."""
    config = desktop("", 'version = 1\naccess = "read"\n', DESKTOP_ALLOW_CHANGES="true")
    assert config.access == "read"
    config = desktop("", WRITE_POLICY, DESKTOP_ALLOW_CHANGES="true")
    assert config.access == "write"


def test_hard_limit_field_with_a_policy_file_is_a_clear_error(desktop):
    from heretto_ccms_mcp.policy import PolicyError

    with pytest.raises(
        PolicyError, match="cannot be combined with HERETTO_WRITE_PATHS"
    ):
        desktop(
            "",
            WRITE_POLICY,
            DESKTOP_ALLOW_CHANGES="true",
            HERETTO_WRITE_PATHS="dev/docs/documents/x",
        )


def test_suggestions_only_from_the_form_combines_with_a_policy_file(desktop):
    config = desktop(
        "", WRITE_POLICY, DESKTOP_ALLOW_CHANGES="true", DESKTOP_SUGGEST_ONLY="true"
    )
    assert config.suggest_only is True


def test_without_the_extension_nothing_changes(monkeypatch, settings):
    from heretto_ccms_mcp import config

    assert config.desktop_access is None
    settings.heretto_access = "write"
    assert config.policy_config(settings).access == "write"


def test_beta_switch_turns_on_every_beta_tool():
    env = form(DESKTOP_BETA_TOOLS="true")
    prepare_env(env)
    assert set(env["HERETTO_ENABLE_TOOLS"].split(",")) == BETA_TOOLS


def test_beta_tools_stay_off_by_default():
    env = form(DESKTOP_BETA_TOOLS="false")
    prepare_env(env)
    assert "HERETTO_ENABLE_TOOLS" not in env


def manifest():
    return json.loads(MANIFEST.read_text())


def test_manifest_passes_exactly_the_form_variables():
    env = manifest()["server"]["mcp_config"]["env"]
    assert set(env) == set(FORM_VARIABLES)


def test_manifest_variables_are_real_settings():
    fields = {
        f"HERETTO_{name[len('heretto_'):].upper()}" for name in Settings.model_fields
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
    fields = manifest()["user_config"]
    assert fields["suggest_only"]["title"] == "Suggestions only"
    assert fields["suggest_only"]["default"] is False
    assert "anywhere the account can" in fields["allow_changes"]["description"]
    assert "never your own" in fields["account"]["description"]
    assert "limit where you can work" in fields["allow_changes"]["description"]
