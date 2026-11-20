"""The Claude Desktop extension: its settings form and launcher."""

import json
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
    env = form(HERETTO_WRITE_BRANCHES="")
    prepare_env(env)
    assert env == {"HERETTO_WRITE_BRANCHES": ""}


def test_read_only_unless_changes_are_allowed():
    env = form(
        DESKTOP_ALLOW_CHANGES="false",
        HERETTO_WRITE_PATHS="dev/docs/documents/sandbox",
        HERETTO_AGENT_ID="claude-desktop",
    )
    prepare_env(env)
    assert env == {}


def test_allowing_changes_turns_on_writing():
    env = form(
        DESKTOP_ALLOW_CHANGES="true",
        HERETTO_WRITE_PATHS="dev/docs/documents/sandbox",
        HERETTO_AGENT_ID="claude-desktop",
    )
    prepare_env(env)
    assert env == {
        "HERETTO_ACCESS": "write",
        "HERETTO_WRITE_PATHS": "dev/docs/documents/sandbox",
        "HERETTO_AGENT_ID": "claude-desktop",
    }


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
