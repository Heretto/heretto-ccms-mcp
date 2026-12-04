"""File types, and files an agent uploads from the local disk.

A file's type comes from its name, never from the agent, and binary files are
checked against their first bytes, so a file's extension matches its content.
Heretto's REST API stores binary files as ``application/octet-stream``; the
client uploads them as Heretto's web app does so they keep their real type,
and the extension still decides what a stored file is. Uploads are read only
from the folders the administrator lists in ``HERETTO_UPLOAD_DIRS``; otherwise
an agent could send any file on the machine to Heretto.
"""

from __future__ import annotations

import os
import posixpath
import stat
from pathlib import Path
from typing import Optional, Sequence

from .content import XML_EXTENSIONS, ContentError, check_well_formed, is_xml

MAX_UPLOAD_BYTES = 50 * 1024 * 1024

# Types for text the agent writes as a string.
TEXT_TYPES = {
    **{ext: "application/xml" for ext in XML_EXTENSIONS},
    ".svg": "image/svg+xml",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".css": "text/css",
    ".html": "text/html",
    ".htm": "text/html",
    ".json": "application/json",
}

BINARY_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
    ".mp4": "video/mp4",
}

FILE_TYPES = {**TEXT_TYPES, **BINARY_TYPES}

# Types Heretto may report under another name.
_ALIASES = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg"}


def _signature(mime: str, data: bytes) -> bool:
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/gif":
        return data.startswith((b"GIF87a", b"GIF89a"))
    if mime == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    if mime == "application/pdf":
        return data.startswith(b"%PDF-")
    if mime == "video/mp4":
        return data[4:8] == b"ftyp"
    return False


VIEWABLE_IMAGES = ("image/png", "image/jpeg", "image/gif", "image/webp")


def normalize(mime: Optional[str]) -> str:
    mime = (mime or "").split(";")[0].strip().lower()
    return _ALIASES.get(mime, mime)


def file_type(name: str) -> str:
    """The MIME type for a file name, refused if the extension isn't supported."""
    ext = posixpath.splitext(name.lower())[1]
    if ext not in FILE_TYPES:
        raise ContentError(
            f"Unsupported file type for {name!r}; supported extensions: "
            f"{', '.join(sorted(FILE_TYPES))}"
        )
    return FILE_TYPES[ext]


def text_type(name: str) -> str:
    """The MIME type for a text file the agent writes as a string."""
    mime = file_type(name)
    if mime in BINARY_TYPES.values():
        raise ContentError(
            f"{name!r} is a binary file ({mime}); use upload_file to upload it"
        )
    return mime


def stored_type(name: Optional[str]) -> Optional[str]:
    """The type of a stored file, from its name; None if it isn't supported."""
    return FILE_TYPES.get(posixpath.splitext((name or "").lower())[1])


def is_text(mime: Optional[str], name: Optional[str]) -> bool:
    """Whether a stored resource holds text: judged by its name, or by its
    stored type when the extension isn't one this server knows."""
    known = stored_type(name)
    if known:
        return known in TEXT_TYPES.values()
    mime = normalize(mime)
    return is_xml(mime) or mime.startswith("text/") or mime == "application/json"


def check_file(name: str, data: bytes) -> str:
    """Check a file's content against the type its name gives; return the type."""
    mime = file_type(name)
    if not data:
        raise ContentError(f"{name!r} is empty")
    if is_xml(mime, name):
        check_well_formed(data)
    elif mime in TEXT_TYPES.values():
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise ContentError(f"{name!r} must be UTF-8 text") from None
    elif not _signature(mime, data):
        raise ContentError(f"{name!r} doesn't look like {mime}; check the file")
    return mime


def image_type(data: bytes) -> Optional[str]:
    """The type of an image an agent can be shown, from its first bytes."""
    return next((m for m in VIEWABLE_IMAGES if _signature(m, data)), None)


class OutsideUploadFolders(ContentError):
    """The file is outside the upload folders (the settings may let the
    person approve it: upload_outside)."""


def read_upload(path: str, upload_dirs: Sequence[Path]) -> tuple[str, bytes]:
    """Read a file the agent names, if it is inside one of ``upload_dirs``.

    ``upload_dirs`` must already be resolved (no symlinks). The path is resolved
    too, so neither ``..`` nor a symlink can lead outside them. Hidden files and
    folders are refused, so an env file or a repository's ``.git`` placed in an
    upload folder can't be sent.
    """
    if not upload_dirs:
        raise ContentError("Uploads are not enabled; set HERETTO_UPLOAD_DIRS")
    given = Path(path).expanduser()
    if not given.is_absolute():
        raise ContentError(f"The path must be absolute: {path}")
    real = Path(os.path.realpath(given))
    root = next((d for d in upload_dirs if real.is_relative_to(d)), None)
    if root is None:
        raise OutsideUploadFolders(
            f"{path} is outside the upload folders: "
            f"{', '.join(str(d) for d in upload_dirs)}"
        )
    if any(part.startswith(".") for part in real.relative_to(root).parts):
        raise ContentError(f"Hidden files and folders can't be uploaded: {path}")
    try:
        # Non-blocking, so a FIFO can't hang the server before the check below.
        flags = (
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        )
        fd = os.open(real, flags)
    except FileNotFoundError:
        raise ContentError(f"No such file: {path}") from None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ContentError(f"{path} is not a file")
    with os.fdopen(fd, "rb") as f:
        data = f.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise ContentError(
            f"{path} is too large to upload (limit {MAX_UPLOAD_BYTES // 2**20} MB)"
        )
    return real.name, data
