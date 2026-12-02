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


# What the server reads must be what was written (security review, M1)


@pytest.mark.parametrize(
    "value",
    ["bot HERETTO_ACCESS=write", "a\x0bb", "a\x85b", "a\x1cb", "a b", "a\tb"],
)
def test_line_separators_and_control_characters_are_refused(tmp_path, value):
    path = tmp_path / ".env"
    with pytest.raises(ValueError, match="control characters"):
        envfile.update(path, {"HERETTO_AGENT_ID": value})
    assert not path.exists()


def test_only_real_line_breaks_split_lines(tmp_path):
    path = tmp_path / ".env"
    path.write_text("# a note\nHERETTO_ORG=acme\r\nHERETTO_ACCOUNT=bot@acme.com\r")
    envfile.update(path, {"HERETTO_AGENT_ID": "bot"})
    assert envfile.read(path) == {
        "HERETTO_ORG": "acme",
        "HERETTO_ACCOUNT": "bot@acme.com",
        "HERETTO_AGENT_ID": "bot",
    }
    assert "# a note" in path.read_text()


@pytest.mark.parametrize(
    "value,written",
    [
        ("dev/docs:suggest+create,staging", "dev/docs:suggest+create,staging"),
        ("/My Docs/guide.md #1", "'/My Docs/guide.md #1'"),
        ("a\\nb", "'a\\nb'"),  # no escapes inside single quotes
        ('say "hi"', "'say \"hi\"'"),
    ],
)
def test_values_read_back_exactly_as_the_server_reads_them(tmp_path, value, written):
    from dotenv import dotenv_values

    path = tmp_path / ".env"
    envfile.update(path, {"HERETTO_STYLE_GUIDE": value})
    assert path.read_text() == f"HERETTO_STYLE_GUIDE={written}\n"
    assert dotenv_values(path)["HERETTO_STYLE_GUIDE"] == value
    assert envfile.read(path)["HERETTO_STYLE_GUIDE"] == value


def test_an_apostrophe_with_special_characters_is_refused(tmp_path):
    with pytest.raises(ValueError, match="apostrophe"):
        envfile.update(tmp_path / ".env", {"HERETTO_STYLE_GUIDE": "/Sam's docs/g.md"})


@pytest.mark.parametrize("value", ["${HERETTO_ORG}", "a $b", "$HOME/x"])
def test_a_dollar_sign_is_refused(tmp_path, value):
    # The server's reader expands ${...}, even inside quotes.
    with pytest.raises(ValueError, match="dollar"):
        envfile.update(tmp_path / ".env", {"HERETTO_STYLE_GUIDE": value})


def test_names_match_whatever_their_case(tmp_path):
    path = tmp_path / ".env"
    path.write_text("heretto_write_paths=dev/a\nHERETTO_Write_Paths=dev/b\n# x\n")
    envfile.update(path, {"HERETTO_WRITE_PATHS": None})
    assert path.read_text() == "# x\n"
    path.write_text("heretto_org=old\n")
    assert envfile.read(path) == {"HERETTO_ORG": "old"}
    envfile.update(path, {"HERETTO_ORG": "new"})
    assert path.read_text() == "HERETTO_ORG=new\n"


def test_a_file_that_wouldnt_read_back_is_not_written(tmp_path):
    path = tmp_path / ".env"
    # A multi-line quoted value the line editor can't keep intact.
    original = 'HERETTO_STYLE_GUIDE="a\nHERETTO_ORG=x"\n'
    path.write_text(original)
    with pytest.raises(ValueError, match="read back"):
        envfile.update(path, {"HERETTO_ORG": "acme"})
    assert path.read_text() == original
