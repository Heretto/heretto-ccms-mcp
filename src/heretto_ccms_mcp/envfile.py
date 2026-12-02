"""Read and update a ``NAME=value`` settings file, keeping everything else.

The settings app changes only the settings it manages. Comments, blank lines,
unknown lines and their order stay as the person wrote them. A changed setting
is rewritten where it was; a new one goes at the end; a removed one is deleted
(with every duplicate of it). The file is replaced atomically, readable only by
its owner, and never written through a symlink.
"""

from __future__ import annotations

import io
import os
import re
import unicodedata
from pathlib import Path
from typing import Mapping, Optional

from dotenv import dotenv_values

from .state import _open_private

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")
# The server's reader (python-dotenv) breaks lines only at these.
_BREAKS = re.compile(r"\r\n|\n|\r")
# Written as they are; anything else is single-quoted (no escapes inside
# single quotes; a $ is refused, as the reader expands ${...} even there).
_PLAIN = re.compile(r"[A-Za-z0-9_./:@,+=~-]*")
_FORBIDDEN_CATEGORIES = {"Cc", "Zl", "Zp"}


def _lines(text: str) -> list[str]:
    lines = _BREAKS.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def check_text(name: str, value: str) -> None:
    """Refuse control characters and line or paragraph separators, which
    readers split or treat differently."""
    if any(unicodedata.category(c) in _FORBIDDEN_CATEGORIES for c in value):
        raise ValueError(f"{name} can't contain line breaks or control characters")


def read(path: Path) -> dict[str, str]:
    """The settings in the file, by name in capitals, as the server reads them
    (python-dotenv; the last of duplicates wins). A missing file has none."""
    path = Path(path)
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for name, value in dotenv_values(path, encoding="utf-8").items():
        if value is not None:
            values[name.upper()] = value
    return values


def _render(name: str, value: str) -> str:
    check_text(name, name)
    check_text(name, value)
    if _PLAIN.fullmatch(value):
        return f"{name}={value}"
    if "$" in value:
        # The server's reader expands ${...}, even inside quotes.
        raise ValueError(f"{name} can't contain a dollar sign ($)")
    if "'" in value:
        raise ValueError(
            f"{name} can't contain an apostrophe (') together with spaces or "
            "other special characters"
        )
    return f"{name}='{value}'"


def update(
    path: Path,
    changes: Mapping[str, Optional[str]],
    header: str = "",
) -> None:
    """Set each setting in ``changes`` (None removes it) and keep the rest.
    Names match whatever their case; other spellings of a changed name go.

    ``header`` is written as the first lines of a new file only."""
    text = render(path, changes, header)
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)  # never write through a planted file
    with _open_private(tmp, os.O_WRONLY | os.O_EXCL) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def render(
    path: Path,
    changes: Mapping[str, Optional[str]],
    header: str = "",
) -> str:
    """The file's new text, checked: read back as the server reads it, every
    changed setting has exactly its new value, and nothing else changed."""
    path = Path(path)
    try:
        old = path.read_text(encoding="utf-8")
        lines = _lines(old)
        new_file = False
    except FileNotFoundError:
        old, lines, new_file = "", [], True
    wanted = {n.upper(): v for n, v in changes.items()}
    rendered = {n: _render(n, v) for n, v in wanted.items() if v is not None}
    placed: set[str] = set()
    result: list[str] = []
    for line in lines:
        match = _LINE.match(line)
        name = match.group(1).upper() if match else None
        if name in wanted:
            if name in rendered and name not in placed:
                result.append(rendered[name])
                placed.add(name)
            continue  # removed, another spelling, or a duplicate
        result.append(line)
    missing = [n for n in wanted if n in rendered and n not in placed]
    if missing:
        if new_file and header:
            result.extend(header.rstrip("\n").splitlines())
        elif result and result[-1].strip():
            result.append("")
        result.extend(rendered[n] for n in missing)
    text = "\n".join(result).rstrip("\n") + "\n" if result else ""

    def parsed(source: str) -> dict[str, str]:
        found = dotenv_values(stream=io.StringIO(source))
        return {k.upper(): v for k, v in found.items() if v is not None}

    before, after = parsed(old), parsed(text)
    expected = {k: v for k, v in before.items() if k not in wanted}
    expected.update({k: v for k, v in wanted.items() if v is not None})
    if after != expected:
        bad = sorted(
            k for k in set(after) | set(expected) if after.get(k) != expected.get(k)
        )
        raise ValueError(
            "The settings file wouldn't read back as intended "
            f"({', '.join(bad)}); nothing was saved"
        )
    return text
