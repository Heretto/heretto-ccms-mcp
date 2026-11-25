"""The DITA plugin's packaging: what Claude Code loads must be well-formed, and
must match the MCP server's real tools."""

import json
import re
from pathlib import Path

import pytest

from heretto_ccms_mcp.config import Settings
from heretto_ccms_mcp.server import TOOLS

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "dita-plugin"
NAME = "heretto-dita"
PREFIX = f"mcp__plugin_{NAME}_heretto-ccms__"
PLAIN = "mcp__heretto-ccms__"
TOOL_NAMES = {tool.name for tool in TOOLS}
SKILLS = ["dita-authoring", "dita-review", "dita-reference"]
WRITE_TOOLS = {
    "add_draft_comment",
    "checkout_document",
    "commit_change",
    "begin_change",
    "begin_work",
    "create_document",
    "create_folder",
    "edit_document",
    "finish_work",
    "publish",
    "release_document",
    "replace_file",
    "resolve_draft_comment",
    "resolve_suggestion",
    "suggest_change",
    "update_document_content",
    "update_metadata",
    "upload_file",
}


def front_matter(path: Path) -> tuple[dict, str]:
    text = path.read_text()
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    assert match, f"{path} has no front matter"
    lines = (line.partition(": ") for line in match.group(1).splitlines())
    return {key: value for key, _, value in lines}, match.group(2)


def test_manifest():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == NAME
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["description"]


def test_mcp_config_starts_the_server():
    servers = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]
    server = servers["heretto-ccms"]
    assert server["args"] == ["-m", "heretto_ccms_mcp"]
    assert "HERETTO_ENV_FILE" in server["env"]


@pytest.mark.parametrize("skill", SKILLS)
def test_skills_have_valid_front_matter(skill):
    meta, body = front_matter(PLUGIN / "skills" / skill / "SKILL.md")
    assert meta["name"] == skill
    assert len(meta["description"]) > 40
    assert meta["when_to_use"]
    assert len(body.splitlines()) < 500


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_files_named_in_a_skill_exist(skill):
    folder = PLUGIN / "skills" / skill
    for name in re.findall(
        r"`(reference/[\w.-]+\.md)`", (folder / "SKILL.md").read_text()
    ):
        assert (folder / name).exists(), name


def test_reference_skill_lists_every_reference_file():
    folder = PLUGIN / "skills" / "dita-reference"
    text = (folder / "SKILL.md").read_text()
    for path in (folder / "reference").glob("*.md"):
        assert f"reference/{path.name}" in text, path.name


def tools_named_in(text: str) -> set[str]:
    named = set(re.findall(r"`([a-z]+(?:_[a-z]+)+)`", text))
    return {
        name
        for name in named
        if re.fullmatch(
            r"(get|read|find|list|begin|finish|edit|create|update|resolve|add|suggest|declare|commit|upload|replace|check|release|download)_\w+",
            name,
        )
    }


@pytest.mark.parametrize(
    "path",
    [
        "skills/dita-authoring/SKILL.md",
        "skills/dita-review/SKILL.md",
        "agents/dita-reviewer.md",
        "README.md",
    ],
)
def test_only_real_tools_are_named(path):
    named = tools_named_in((PLUGIN / path).read_text())
    assert named, "expected tool names"
    assert not named - TOOL_NAMES - edit_ops()


def edit_ops() -> set[str]:
    description = next(t for t in TOOLS if t.name == "edit_document").description
    return set(re.findall(r"(?:^|- |; )([a-z_]+) \{", description, re.M))


def test_every_edit_operation_is_found_in_the_tool_description():
    assert {"insert_element", "replace_text", "resolve_comment"} <= edit_ops()
    assert len(edit_ops()) == 14


def test_authoring_skill_covers_every_edit_operation():
    text = (PLUGIN / "skills" / "dita-authoring" / "SKILL.md").read_text()
    missing = {op for op in edit_ops() if f"`{op}`" not in text}
    assert not missing


def test_examples_in_the_authoring_skill_are_valid_dita():
    from lxml import etree

    text = (PLUGIN / "skills" / "dita-authoring" / "SKILL.md").read_text()
    map_dtd = etree.DTD(str(PLUGIN / "dtd" / "map.dtd"))
    keydef = re.search(r"<keydef.*?</keydef>", text, re.S).group(0)
    warehouse = re.search(r'<topicref href="w-warnings[^>]*/>', text).group(0)
    document = etree.fromstring(f"<map>{keydef}{warehouse}</map>")
    assert map_dtd.validate(document), map_dtd.error_log


def test_reviewer_agent_cannot_change_content():
    meta, body = front_matter(PLUGIN / "agents" / "dita-reviewer.md")
    assert meta["name"] == "dita-reviewer"
    tools = {t.strip() for t in meta["tools"].split(",")}
    # Each tool under both names: the plugin's own server, and a server the
    # user connects as heretto-ccms (e.g. --strict-mcp-config).
    plugin = {t.removeprefix(PREFIX) for t in tools if t.startswith(PREFIX)}
    plain = {t.removeprefix(PLAIN) for t in tools if t.startswith(PLAIN)}
    assert plugin == plain and len(tools) == 2 * len(plugin)
    bare = plugin
    assert bare <= TOOL_NAMES
    assert not bare & WRITE_TOOLS
    assert "read_document" in bare and "list_reviews" in bare
    assert "VERDICT: APPROVED" in body and "VERDICT: CHANGES REQUESTED" in body


def test_reviewer_agent_name_matches_the_gate_default():
    gate = json.loads((PLUGIN / "review-gate.json").read_text())
    meta, _ = front_matter(PLUGIN / "agents" / "dita-reviewer.md")
    assert gate["reviewer"] == f"{NAME}:{meta['name']}"


def hooks() -> dict:
    return json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]


def matchers(event: str) -> list[str]:
    return [group.get("matcher", "") for group in hooks()[event]]


def _matches(event: str, tool: str) -> list[str]:
    return [m for m in matchers(event) if m and re.search(m, tool)]


@pytest.mark.parametrize(
    "event,tool",
    [
        ("PreToolUse", "finish_work"),
        ("PreToolUse", "create_document"),
        ("PostToolUse", "edit_document"),
    ],
)
def test_hooks_match_the_tool_under_either_server_name(event, tool):
    assert _matches(event, f"{PREFIX}{tool}")
    assert _matches(event, f"{PLAIN}{tool}")
    # ...and nothing else: not another tool, nor another server's.
    assert not _matches(event, f"{PLAIN}{tool}_extra")
    assert not _matches(event, f"mcp__other__{tool}")


def test_reviews_are_recorded_when_the_subagent_stops():
    assert "SubagentStop" in hooks()


def test_every_hook_command_exists():
    commands = [
        hook["command"]
        for groups in hooks().values()
        for group in groups
        for hook in group["hooks"]
    ]
    assert commands
    for command in commands:
        for name in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+\.py)", command):
            assert (PLUGIN / name).exists(), name


def test_plugin_settings_stay_out_of_the_servers_namespace():
    # The server refuses to start on an unknown HERETTO_ variable, and it
    # inherits the plugin's environment.
    known = {name.upper() for name in Settings.model_fields}
    known |= {"HERETTO_ENV_FILE", "HERETTO_STATE_DIR"}
    used = set()
    for path in PLUGIN.rglob("*"):
        if path.suffix in {".py", ".json", ".md"} and "dtd" not in path.parts:
            used |= set(re.findall(r"HERETTO_[A-Z_]+", path.read_text()))
    assert used, "expected the plugin to use the server's settings"
    assert not used - known


def test_plugin_is_mentioned_in_the_main_readme():
    assert "dita-plugin" in (ROOT / "README.md").read_text()
