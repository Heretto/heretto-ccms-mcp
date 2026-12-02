"""The settings file editor: changes only what it manages, keeps the rest."""

import os
import stat

import pytest

from heretto_ccms_mcp import envfile


def test_read_handles_comments_quotes_and_duplicates(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "# mine\nHERETTO_ORG=acme\nexport HERETTO_ACCOUNT='bot@acme.com'\n"
        'HERETTO_AGENT_ID="a b" \nHERETTO_ORG=other # later wins\nnot a setting\n'
    )
    assert envfile.read(path) == {
        "HERETTO_ORG": "other",
        "HERETTO_ACCOUNT": "bot@acme.com",
        "HERETTO_AGENT_ID": "a b",
    }
    assert envfile.read(tmp_path / "missing") == {}


def test_update_keeps_comments_order_and_unknown_lines(tmp_path):
    path = tmp_path / ".env"
    path.write_text(
        "# my notes\nHERETTO_ORG=acme\n\nHERETTO_WHEN_LOCKED=wait  # keep\n"
        "HERETTO_ACCESS=write\nHERETTO_ACCESS=read\n"
    )
    envfile.update(
        path,
        {"HERETTO_ORG": "beta", "HERETTO_ACCESS": None, "HERETTO_AGENT_ID": "bot"},
    )
    assert path.read_text() == (
        "# my notes\nHERETTO_ORG=beta\n\nHERETTO_WHEN_LOCKED=wait  # keep\n"
        "\nHERETTO_AGENT_ID=bot\n"
    )


def test_new_file_is_private_with_a_header(tmp_path):
    path = tmp_path / "sub" / ".env"
    envfile.update(path, {"HERETTO_ORG": "acme", "HERETTO_PROFILE": None}, "# hi\n")
    assert path.read_text() == "# hi\nHERETTO_ORG=acme\n"
    if os.name != "nt":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_values_needing_quotes_are_quoted(tmp_path):
    path = tmp_path / ".env"
    envfile.update(path, {"HERETTO_STYLE_GUIDE": "/My Docs/guide.md #1"})
    assert envfile.read(path)["HERETTO_STYLE_GUIDE"] == "/My Docs/guide.md #1"
    with pytest.raises(ValueError, match="line break"):
        envfile.update(path, {"HERETTO_ORG": "a\nHERETTO_ACCESS=write"})


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges")
def test_never_writes_through_a_planted_symlink(tmp_path):
    path = tmp_path / ".env"
    target = tmp_path / "elsewhere"
    target.write_text("keep")
    (tmp_path / ".env.tmp").symlink_to(target)
    (tmp_path / "..env.tmp").unlink(missing_ok=True)
    os.symlink(target, tmp_path / "..env.tmp")
    envfile.update(path, {"HERETTO_ORG": "acme"})
    assert target.read_text() == "keep"
    assert envfile.read(path) == {"HERETTO_ORG": "acme"}
