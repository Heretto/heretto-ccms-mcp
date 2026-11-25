"""Planting problems in the corpus before a story loads it."""

from __future__ import annotations


def apply(files: dict[str, bytes], edits) -> dict[str, bytes]:
    """Apply (file, old, new) text replacements; each ``old`` must occur in
    its file exactly once, so a corpus change can't silently drop a plant."""
    files = dict(files)
    for name, old, new in edits:
        text = files[name].decode("utf-8")
        if text.count(old) != 1:
            raise ValueError(f"{old!r} isn't in {name} exactly once")
        files[name] = text.replace(old, new).encode("utf-8")
    return files


def planter(*edits):
    """An overlay that applies ``edits``."""
    return lambda files: apply(files, edits)
