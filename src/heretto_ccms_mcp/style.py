"""The administrator's style guide, served to agents in relevant pieces.

The guide is Markdown. Each ``##`` section names, on an ``Applies to:`` line,
the topic types and elements it covers (``all`` for every topic), and each
rule is a list item starting with an ID in brackets, such as ``**[TASK-CMD]**``.
Agents ask for the rules about what they're writing, or for rules by ID, so
they get the guidance that matters without the whole guide each time.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

MAX_GUIDE_BYTES = 512 * 1024
_APPLIES = re.compile(r"^Applies to:\s*(.+)$", re.MULTILINE | re.IGNORECASE)
_RULE = re.compile(r"^- \*\*\[([A-Z0-9-]+)\]\*\*.*(?:\n(?!- |\n|#).*)*", re.MULTILINE)
_RULE_ID = re.compile(r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+$")


class StyleGuideError(ValueError):
    """The style guide can't be read, or the request matches nothing in it."""


def _load(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        raise StyleGuideError(f"Can't read the style guide at {path}") from None
    if len(data) > MAX_GUIDE_BYTES:
        raise StyleGuideError(f"The style guide is over {MAX_GUIDE_BYTES // 1024} KB")
    return data.decode("utf-8", errors="replace")


def _sections(text: str) -> list[tuple[str, set[str]]]:
    """Each ``##`` section's text and the subjects it applies to."""
    parts = re.split(r"(?m)^(?=## )", text)
    sections = []
    for part in parts[1:]:
        applies = _APPLIES.search(part)
        subjects = (
            {s.strip().lower() for s in applies.group(1).split(",")}
            if applies
            else set()
        )
        sections.append((part.rstrip() + "\n", subjects))
    return sections


def style_rules(path: Path, about: Optional[str]) -> str:
    """The guide's rules about ``about``: topic types, element names or rule
    IDs, separated by commas or spaces. None returns the whole guide."""
    text = _load(path)
    if not about or not about.strip():
        return text
    words = [w for w in re.split(r"[,\s]+", about.strip()) if w]
    ids = {w.upper() for w in words if _RULE_ID.match(w)}
    subjects = {w.lower() for w in words if not _RULE_ID.match(w)}
    sections = _sections(text)

    if ids:
        rules = {m.group(1): m.group(0).rstrip() for m in _RULE.finditer(text)}
        missing = sorted(ids - set(rules))
        if missing:
            raise StyleGuideError(f"No rules with ID {', '.join(missing)}")
        picked = [rules[i] for i in rules if i in ids]
        if not subjects:
            return "\n".join(picked) + "\n"
    else:
        picked = []

    chosen = [
        body for body, applies in sections if "all" in applies or applies & subjects
    ]
    if subjects and not any(applies & subjects for _, applies in sections):
        known = sorted({s for _, applies in sections for s in applies} - {"all"})
        raise StyleGuideError(
            f"The style guide has no section about {', '.join(sorted(subjects))}. "
            f"It covers: {', '.join(known)}"
        )
    return "\n".join(picked + chosen)
