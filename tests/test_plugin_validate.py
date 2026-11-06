"""The DITA plugin's DTD validation: as a command, and as the hook that checks
new topics before they reach Heretto."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "dita-plugin" / "scripts" / "validate_dita.py"
CREATE = "mcp__plugin_heretto-dita_heretto-ccms__create_document"

TASK_DOCTYPE = '<!DOCTYPE task PUBLIC "-//OASIS//DTD DITA Task//EN" "task.dtd">'
CONCEPT_DOCTYPE = (
    '<!DOCTYPE concept PUBLIC "-//OASIS//DTD DITA Concept//EN" "concept.dtd">'
)
MAP_DOCTYPE = '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">'
GOOD_TASK = (
    f'<?xml version="1.0"?>{TASK_DOCTYPE}<task id="t"><title>Install</title>'
    "<taskbody><steps><step><cmd>Mount it.</cmd></step></steps></taskbody></task>"
)
TWO_TITLES = GOOD_TASK.replace("</title>", "</title><title>Again</title>")
UNKNOWN_ELEMENT = GOOD_TASK.replace("<cmd>", "<cmd><bogus/>")
BAD_ATTRIBUTE = GOOD_TASK.replace("<step>", '<step importance="huge">')
NBSP = GOOD_TASK.replace("Mount it.", "Mount&nbsp;it.")


def validate(*args, stdin=None, env=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )


def hook(name, content, env=None):
    done = validate(
        "--hook",
        stdin=json.dumps(
            {
                "hook_event_name": "PreToolUse",
                "tool_name": CREATE,
                "tool_input": {"name": name, "content": content, "folder_id": "f"},
            }
        ),
        env=env,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout) if done.stdout.strip() else {}


def denied(output):
    return output.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"


def write(tmp_path, content, name="t-x.dita"):
    path = tmp_path / name
    path.write_text(content)
    return str(path)


@pytest.mark.parametrize(
    "content",
    [
        GOOD_TASK,
        f'<?xml version="1.0"?>{CONCEPT_DOCTYPE}<concept id="c"><title>A</title>'
        "<conbody><p>Text.</p></conbody></concept>",
        f'<?xml version="1.0"?>{MAP_DOCTYPE}<map><title>M</title>'
        '<topicref href="a.dita"/><reltable><relrow><relcell/></relrow></reltable>'
        "</map>",
    ],
)
def test_valid_documents_pass(tmp_path, content):
    done = validate(write(tmp_path, content))
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize(
    "content, expected",
    [
        (TWO_TITLES, "title"),
        (UNKNOWN_ELEMENT, "bogus"),
        (BAD_ATTRIBUTE, "importance"),
        (NBSP, "nbsp"),
        ("<task><title>Unclosed</task>", "title"),
    ],
)
def test_invalid_documents_fail_and_say_why(tmp_path, content, expected):
    path = write(tmp_path, content)
    done = validate(path)
    assert done.returncode == 1
    assert "t-x.dita" in done.stdout
    assert expected in done.stdout


def test_every_file_is_reported(tmp_path):
    good = write(tmp_path, GOOD_TASK, "t-good.dita")
    bad = write(tmp_path, TWO_TITLES, "t-bad.dita")
    done = validate(good, bad)
    assert done.returncode == 1
    assert "t-bad.dita" in done.stdout


def test_documents_without_a_known_doctype_are_skipped_not_failed(tmp_path):
    custom = (
        '<?xml version="1.0"?><!DOCTYPE task PUBLIC "-//ACME//DTD Task//EN" '
        '"acme-task.dtd"><task id="t"><title>A</title><anything/></task>'
    )
    for content in (custom, '<topic id="t"><title>A</title></topic>'):
        done = validate(write(tmp_path, content))
        assert done.returncode == 0, done.stdout
        assert "skipped" in done.stdout.lower()


def test_the_network_is_never_used(tmp_path):
    # A system identifier pointing off the machine must not be fetched.
    content = GOOD_TASK.replace('"task.dtd"', '"http://127.0.0.1:9/nothing/task.dtd"')
    done = validate(write(tmp_path, content))
    assert done.returncode == 0, done.stdout


@pytest.mark.parametrize(
    "subset",
    [
        '<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;">',
        '<!ENTITY x SYSTEM "file:///etc/passwd">',
    ],
)
def test_documents_defining_their_own_entities_are_refused(tmp_path, subset):
    content = GOOD_TASK.replace('"task.dtd">', f'"task.dtd" [{subset}]>')
    done = validate(write(tmp_path, content))
    assert done.returncode == 1
    assert "internal" in done.stdout.lower()


def test_hook_refuses_an_invalid_new_topic():
    output = hook("t-x.dita", TWO_TITLES)
    assert denied(output)
    assert "title" in output["hookSpecificOutput"]["permissionDecisionReason"]


def test_hook_passes_a_valid_new_topic():
    assert not denied(hook("t-x.dita", GOOD_TASK))


def test_hook_ignores_other_file_types():
    assert not denied(hook("notes.md", "# <not xml"))


def test_hook_checks_maps():
    assert denied(hook("m.ditamap", MAP_DOCTYPE + "<map><bogus/></map>"))


def test_hook_lets_writes_through_without_lxml(tmp_path):
    fake = tmp_path / "lxml"
    fake.mkdir()
    (fake / "__init__.py").write_text("raise ImportError('no lxml here')")
    output = hook("t-x.dita", TWO_TITLES, env={"PYTHONPATH": str(tmp_path)})
    assert not denied(output)


# The flattened DTDs: these stand in for the OASIS modules, so they must keep
# the rules the modules state.

STEP_WITHOUT_CMD = GOOD_TASK.replace(
    "<step><cmd>Mount it.</cmd></step>", "<step><info>Mount it.</info></step>"
)
CMD_AFTER_INFO = GOOD_TASK.replace(
    "<cmd>Mount it.</cmd>", "<info>First.</info><cmd>Mount it.</cmd>"
)
BAD_ENUM = GOOD_TASK.replace("<title>", '<title translate="maybe">', 1)
TEXT_IN_STEPS = GOOD_TASK.replace("<steps>", "<steps>Loose text")
EMPTY_STEPS = GOOD_TASK.replace("<step><cmd>Mount it.</cmd></step>", "")


@pytest.mark.parametrize(
    "content",
    [STEP_WITHOUT_CMD, CMD_AFTER_INFO, BAD_ENUM, TEXT_IN_STEPS, EMPTY_STEPS],
)
def test_content_models_are_enforced(tmp_path, content):
    assert validate(write(tmp_path, content)).returncode == 1


def test_a_map_can_use_the_glossary_and_key_markup(tmp_path):
    content = (
        f'<?xml version="1.0"?>{MAP_DOCTYPE}<map><title>M</title>'
        '<keydef keys="k" href="a.dita"/>'
        "<topichead><topicmeta><navtitle>G</navtitle></topicmeta>"
        '<topicref keys="t" href="g.dita" type="glossentry"/></topichead></map>'
    )
    done = validate(write(tmp_path, content))
    assert done.returncode == 0, done.stdout


@pytest.mark.parametrize(
    "public_id, root, body",
    [
        (
            "-//OASIS//DTD DITA Topic//EN",
            "topic",
            '<topic id="a"><title>T</title></topic>',
        ),
        (
            "-//OASIS//DTD DITA Reference//EN",
            "reference",
            '<reference id="a"><title>T</title></reference>',
        ),
        (
            "-//OASIS//DTD DITA Glossary Entry//EN",
            "glossentry",
            '<glossentry id="a"><glossterm>T</glossterm></glossentry>',
        ),
        (
            "-//OASIS//DTD DITA 1.3 Task//EN",
            "task",
            '<task id="a"><title>T</title></task>',
        ),
        (
            "-//OASIS//DTD DITA BookMap//EN",
            "bookmap",
            "<bookmap><title>T</title></bookmap>",
        ),
    ],
)
def test_every_common_doctype_is_covered(tmp_path, public_id, root, body):
    content = f'<!DOCTYPE {root} PUBLIC "{public_id}" "x.dtd">{body}'
    done = validate(write(tmp_path, content))
    assert done.returncode == 0, done.stdout
    assert ": valid" in done.stdout


def test_validation_does_not_need_the_catalog_in_the_environment(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "XML_CATALOG_FILES"}
    done = subprocess.run(
        [sys.executable, str(SCRIPT), write(tmp_path, GOOD_TASK)],
        capture_output=True,
        text=True,
        env=env,
    )
    assert ": valid" in done.stdout


def test_flat_dtds_have_no_parameter_entities():
    for path in (ROOT / "dita-plugin" / "dtd").glob("*.dtd"):
        assert "<!ENTITY" not in path.read_text()
