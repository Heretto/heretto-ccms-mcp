"""File types and local uploads: types come from the name and are checked
against the bytes; only files inside the upload folders can be read."""

import os

import pytest

from heretto_ccms_mcp.content import ContentError
from heretto_ccms_mcp.files import (
    MAX_UPLOAD_BYTES,
    check_file,
    image_type,
    is_text,
    read_upload,
    text_type,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
GIF = b"GIF89a" + b"\x00" * 16
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 8
PDF = b"%PDF-1.7\n" + b"\x00" * 8
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 8


@pytest.mark.parametrize(
    "name,data,mime",
    [
        ("logo.png", PNG, "image/png"),
        ("Photo.JPG", JPEG, "image/jpeg"),
        ("photo.jpeg", JPEG, "image/jpeg"),
        ("anim.gif", GIF, "image/gif"),
        ("pic.webp", WEBP, "image/webp"),
        ("guide.pdf", PDF, "application/pdf"),
        ("demo.mp4", MP4, "video/mp4"),
        ("icon.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>', "image/svg+xml"),
        ("t.dita", b"<topic id='t'/>", "application/xml"),
        ("notes.txt", b"plain", "text/plain"),
    ],
)
def test_check_file_returns_the_type_for_matching_bytes(name, data, mime):
    assert check_file(name, data) == mime


@pytest.mark.parametrize(
    "name,data",
    [
        ("logo.png", JPEG),  # renamed JPEG
        ("photo.jpg", PNG),
        ("guide.pdf", b"not a pdf"),
        ("pic.webp", b"RIFF\x00\x00\x00\x00WAVE"),
        ("demo.mp4", PNG),
    ],
)
def test_check_file_refuses_bytes_that_dont_match_the_name(name, data):
    with pytest.raises(ContentError, match="doesn't look like"):
        check_file(name, data)


def test_check_file_xml_checks_xml_and_svg():
    with pytest.raises(ContentError, match="not well-formed"):
        check_file("t.dita", b"<topic>")
    with pytest.raises(ContentError, match="not well-formed"):
        check_file("icon.svg", b"<svg>")


def test_check_file_text_must_be_utf8():
    with pytest.raises(ContentError, match="UTF-8"):
        check_file("notes.txt", b"\xff\xfe")


def test_check_file_refuses_unknown_types_and_empty_files():
    with pytest.raises(ContentError, match="Unsupported file type.*\\.png"):
        check_file("tool.exe", b"MZ")
    with pytest.raises(ContentError, match="Unsupported file type"):
        check_file("README", b"x")
    with pytest.raises(ContentError, match="empty"):
        check_file("logo.png", b"")


def test_text_type_is_for_text_only():
    assert text_type("a.ditamap") == "application/xml"
    assert text_type("a.svg") == "image/svg+xml"
    assert text_type("a.md") == "text/markdown"
    with pytest.raises(ContentError, match="upload_file"):
        text_type("logo.png")
    with pytest.raises(ContentError, match="Unsupported file type"):
        text_type("a.exe")


def test_is_text_uses_the_name_then_the_stored_type():
    # Heretto stores binary files, text included, as application/octet-stream.
    assert is_text("application/octet-stream", "notes.txt")
    assert is_text("application/xml", "icon.svg")
    assert not is_text("application/octet-stream", "a.png")
    assert not is_text("application/xml", "a.png")
    assert is_text("application/xml", "a.unknown")
    assert is_text("text/plain; charset=utf-8", "a.unknown")
    assert not is_text("application/octet-stream", "a.bin")
    assert is_text(None, "a.dita")


def test_image_type_sniffs_viewable_images():
    assert image_type(PNG) == "image/png"
    assert image_type(JPEG) == "image/jpeg"
    assert image_type(GIF) == "image/gif"
    assert image_type(WEBP) == "image/webp"
    assert image_type(PDF) is None
    assert image_type(b"<svg/>") is None


@pytest.fixture
def uploads(tmp_path):
    root = tmp_path / "uploads"
    root.mkdir()
    (root / "logo.png").write_bytes(PNG)
    return root


def test_read_upload_reads_a_file_inside_an_upload_folder(uploads):
    assert read_upload(str(uploads / "logo.png"), [uploads]) == ("logo.png", PNG)


def test_read_upload_needs_upload_folders(uploads):
    with pytest.raises(ContentError, match="HERETTO_UPLOAD_DIRS"):
        read_upload(str(uploads / "logo.png"), [])


def test_read_upload_refuses_relative_and_outside_paths(uploads, tmp_path):
    (tmp_path / "secret.png").write_bytes(PNG)
    with pytest.raises(ContentError, match="absolute"):
        read_upload("logo.png", [uploads])
    with pytest.raises(ContentError, match="outside the upload folders"):
        read_upload(str(tmp_path / "secret.png"), [uploads])
    with pytest.raises(ContentError, match="outside the upload folders"):
        read_upload(str(uploads / ".." / "secret.png"), [uploads])


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes, links and FIFOs")
def test_read_upload_refuses_symlinks_out_of_the_folder(uploads, tmp_path):
    (tmp_path / "secret.png").write_bytes(PNG)
    os.symlink(tmp_path / "secret.png", uploads / "link.png")
    os.symlink(tmp_path, uploads / "linkdir")
    with pytest.raises(ContentError, match="outside the upload folders"):
        read_upload(str(uploads / "link.png"), [uploads])
    with pytest.raises(ContentError, match="outside the upload folders"):
        read_upload(str(uploads / "linkdir" / "secret.png"), [uploads])


def test_read_upload_refuses_hidden_files_folders_and_non_files(uploads):
    (uploads / ".env").write_text("HERETTO_API_TOKEN=x")
    (uploads / ".git").mkdir()
    (uploads / ".git" / "a.png").write_bytes(PNG)
    (uploads / "sub").mkdir()
    with pytest.raises(ContentError, match="Hidden"):
        read_upload(str(uploads / ".env"), [uploads])
    with pytest.raises(ContentError, match="Hidden"):
        read_upload(str(uploads / ".git" / "a.png"), [uploads])
    with pytest.raises(ContentError, match="not a file"):
        read_upload(str(uploads / "sub"), [uploads])
    with pytest.raises(ContentError, match="No such file"):
        read_upload(str(uploads / "missing.png"), [uploads])


def test_read_upload_refuses_files_over_the_limit(uploads, monkeypatch):
    import heretto_ccms_mcp.files as files

    monkeypatch.setattr(files, "MAX_UPLOAD_BYTES", 10)
    with pytest.raises(ContentError, match="too large"):
        read_upload(str(uploads / "logo.png"), [uploads])
    assert MAX_UPLOAD_BYTES >= 10 * 1024 * 1024


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes, links and FIFOs")
def test_read_upload_refuses_a_fifo_without_hanging(uploads):
    os.mkfifo(uploads / "pipe.png")
    with pytest.raises(ContentError, match="not a file"):
        read_upload(str(uploads / "pipe.png"), [uploads])


@pytest.mark.parametrize(
    "name, ok",
    [
        ("panel.png", True),
        ("fm200_panel-v2.JPG", True),
        ("front panel.png", False),  # the web upload would write front_panel.png
        ("café.png", False),
        ("100%.png", False),
        ("a,b.png", False),
        ("noextension", False),
        (".png", False),
        ("._panel.png", False),
    ],
)
def test_web_upload_names_are_the_ones_heretto_keeps(name, ok):
    from heretto_ccms_mcp.client import web_upload_name

    assert web_upload_name(name) is ok
