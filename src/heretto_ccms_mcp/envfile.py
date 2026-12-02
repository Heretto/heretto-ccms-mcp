"""Read and update a ``NAME=value`` settings file, keeping everything else.

The settings app changes only the settings it manages. Comments, blank lines,
unknown lines and their order stay as the person wrote them. A changed setting
is rewritten where it was; a new one goes at the end; a removed one is deleted
(with every duplicate of it). The file is replaced atomically, readable only by
its owner, and never written through a symlink.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Mapping, Optional

from .state import _open_private

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$")


def _unquote(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    # An unquoted value ends at an inline comment (" #").
    hash_at = value.find(" #")
    return value[:hash_at].rstrip() if hash_at >= 0 else value


def read(path: Path) -> dict[str, str]:
    """The settings in the file, by name (the last of duplicates wins, as the
    server reads them). A missing file has none."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    values: dict[str, str] = {}
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            values[match.group(1)] = _unquote(match.group(2))
    return values


def _render(name: str, value: str) -> str:
    if "\n" in value or "\r" in value:
        raise ValueError(f"{name} can't contain a line break")
    # The server's reader takes the value as written; quote only what needs it.
    if value != value.strip() or " #" in value or (value[:1] in "\"'" and value):
        if '"' in value:
            raise ValueError(f"{name} can't contain both spaces and quotes")
        return f'{name}="{value}"'
    return f"{name}={value}"


def update(
    path: Path,
    changes: Mapping[str, Optional[str]],
    header: str = "",
) -> None:
    """Set each setting in ``changes`` (None removes it) and keep the rest.

    ``header`` is written as the first lines of a new file only."""
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
        new_file = False
    except FileNotFoundError:
        lines = []
        new_file = True
    rendered = {n: _render(n, v) for n, v in changes.items() if v is not None}
    placed: set[str] = set()
    result: list[str] = []
    for line in lines:
        match = _LINE.match(line)
        name = match.group(1) if match else None
        if name in changes:
            if name in rendered and name not in placed:
                result.append(rendered[name])
                placed.add(name)
            continue  # removed, or a duplicate of one already written
        result.append(line)
    missing = [n for n in changes if n in rendered and n not in placed]
    if missing:
        if new_file and header:
            result.extend(header.rstrip("\n").splitlines())
        elif result and result[-1].strip():
            result.append("")
        result.extend(rendered[n] for n in missing)
    text = "\n".join(result).rstrip("\n") + "\n" if result else ""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)  # never write through a planted file
    with _open_private(tmp, os.O_WRONLY | os.O_EXCL) as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
