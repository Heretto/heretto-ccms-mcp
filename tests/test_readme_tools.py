"""The README's Tools table lists every tool the server has, once, and says
correctly whether each is on by default, comes with changes, or is beta. A
new tool without a row, or a row for a tool that's gone, fails here."""

import re
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"


def _section() -> str:
    text = README.read_text()
    start = text.index("\n## Tools\n")
    end = text.index("\n## ", start + 1)
    return text[start:end]


def _rows() -> dict[str, str]:
    """Each tool named in a row's first cell, with that row's Default cell."""
    rows = {}
    for line in _section().splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        for name in re.findall(r"`([a-z_]+)`", cells[0]):
            assert name not in rows, f"{name} has two rows"
            rows[name] = cells[-1]
    return rows


def test_every_tool_is_in_the_table(server):
    rows = _rows()
    panel_only = set(
        re.findall(
            r"`([a-z_]+)`", _section().split("Only the panels")[0].rsplit("\n\n", 1)[-1]
        )
    )
    assert panel_only == server.APP_TOOLS
    assert set(rows) | panel_only == {t.name for t in server.TOOLS}
    assert not set(rows) & panel_only


def test_the_default_column_matches_the_code(server):
    for name, default in _rows().items():
        if name in server.BETA_TOOLS:
            assert default.startswith("Beta: off"), name
        elif name in server.LOCAL_TOOLS:
            assert default == "When a style guide is set", name
        elif name in server.READ_TOOLS or name in server.SETTINGS_TOOLS:
            assert default.startswith("On"), name
        else:
            assert default.startswith("With changes"), name
            if name in server.UPLOAD_TOOLS:
                assert "upload folders" in default, name
        if name in server.PUBLISH_TOOLS:
            assert "publishing scenarios" in default, name
