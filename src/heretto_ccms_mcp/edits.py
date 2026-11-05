"""Precise edits at an exact, unique piece of a document's text.

A tracked suggestion or a draft comment changes only the matched text; the
rest of the document stays byte-for-byte as it was, unlike a whole-document
rewrite. Text is matched in element content only, never across markup, inside
tags, or inside an existing tracked change.
"""

from __future__ import annotations

import re
from xml.sax.saxutils import escape, quoteattr

from .content import ContentError

_MARKUP = re.compile(r"<[^>]*>")
_REVIEW = re.compile(r"<\?ezd-review-(start|end)\s+([^:?\s]+)(?::([^:?\s]+))?")
_TOKENS = re.compile(r"\s+|\S+")
DISPOSITIONS = ("open", "accepted", "rejected", "completed", "deferred", "duplicate")


def _text_spans(text: str):
    """(start, end, inside_change) for each run of text between markup."""
    open_changes: set[str] = set()
    pos = 0
    for m in _MARKUP.finditer(text):
        if m.start() > pos:
            yield pos, m.start(), bool(open_changes)
        review = _REVIEW.match(m.group(0))
        if review:
            kind, id_, type_ = review.groups()
            if kind == "start" and (type_ or "").startswith("ct-"):
                open_changes.add(id_)
            elif kind == "end":
                open_changes.discard(id_)
        pos = m.end()
    if pos < len(text):
        yield pos, len(text), bool(open_changes)


def locate(text: str, find: str) -> int:
    """Position of ``find`` (plain text) in the document's text; it must occur
    exactly once, outside markup and outside existing tracked changes."""
    if not find.strip():
        raise ContentError("The text to find must not be empty")
    needle = escape(find)
    hits, in_changes = [], 0
    for start, end, inside in _text_spans(text):
        segment = text[start:end]
        at = segment.find(needle)
        while at >= 0:
            if inside:
                in_changes += 1
            else:
                hits.append(start + at)
            at = segment.find(needle, at + 1)
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise ContentError(
            f"{find!r} was found {len(hits)} times; include more surrounding text "
            "so it matches exactly once"
        )
    if in_changes:
        raise ContentError(
            f"{find!r} is inside an existing tracked change (review anchor); it "
            "can't be changed again until that one is accepted or rejected"
        )
    raise ContentError(
        f"{find!r} isn't in the document's text. Match the text exactly, within "
        "one element and without markup"
    )


def _split(old: str, new: str) -> tuple[str, str, str, str]:
    """Common prefix, removed middle, added middle, common suffix (by word)."""
    a, b = _TOKENS.findall(old), _TOKENS.findall(new)
    head = 0
    while head < min(len(a), len(b)) and a[head] == b[head]:
        head += 1
    tail = 0
    while tail < min(len(a), len(b)) - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    return (
        "".join(a[:head]),
        "".join(a[head : len(a) - tail]),
        "".join(b[head : len(b) - tail]),
        "".join(a[len(a) - tail :]),
    )


def _anchor(id_: str, kind: str, author: str, millis: int, body: str) -> str:
    return (
        f"<?ezd-review-start {id_}:{kind}:{author}:{millis}?>{escape(body)}"
        f"<?ezd-review-end {id_}?>"
    )


def suggest(
    text: str, find: str, replace_with: str, author: str, millis: int, id_: str
) -> tuple[str, dict]:
    """Mark replacing ``find`` with ``replace_with`` as a tracked change,
    covering only the words that differ."""
    if find == replace_with:
        raise ContentError("The replacement is the same as the original text")
    at = locate(text, find)
    head, removed, added, tail = _split(find, replace_with)
    marked = escape(head)
    if added:
        marked += _anchor(id_, "ct-ins", author, millis, added)
    if removed:
        marked += _anchor(id_, "ct-del", author, millis, removed)
    marked += escape(tail)
    new = text[:at] + marked + text[at + len(escape(find)) :]
    return new, {"id": id_, "deleted": removed, "inserted": added}


def add_draft_comment(
    text: str, find: str, comment: str, author: str, when: str, id_: str
) -> str:
    """Insert a DITA draft comment right after ``find``."""
    if not comment.strip():
        raise ContentError("The comment must not be empty")
    at = locate(text, find) + len(escape(find))
    element = (
        f"<draft-comment id={quoteattr(id_)} author={quoteattr(author)} "
        f'time={quoteattr(when)} disposition="open">{escape(comment)}</draft-comment>'
    )
    return text[:at] + element + text[at:]


def set_disposition(text: str, comment_id: str, disposition: str) -> str:
    """Set a draft comment's disposition, changing nothing else."""
    if disposition not in DISPOSITIONS:
        raise ContentError(f"disposition must be one of {', '.join(DISPOSITIONS)}")
    pattern = re.compile(
        r"<draft-comment\b[^>]*\bid=\"" + re.escape(comment_id) + r"\"[^>]*>"
    )
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise ContentError(f"No draft comment with id {comment_id!r}")
    tag = matches[0].group(0)
    if re.search(r'\bdisposition="[^"]*"', tag):
        new_tag = re.sub(r'\bdisposition="[^"]*"', f'disposition="{disposition}"', tag)
    else:
        new_tag = tag[:-1] + f' disposition="{disposition}">'
    start, end = matches[0].span()
    return text[:start] + new_tag + text[end:]


def resolve_suggestion(text: str, suggestion_id: str, accept: bool) -> tuple[str, dict]:
    """Accept or reject one tracked change: keep or drop each part's text and
    remove its anchors. Accepting keeps insertions and the moved-to text;
    rejecting keeps deletions and the moved-from text."""
    marker = re.escape(suggestion_id)
    pattern = re.compile(
        r"<\?ezd-review-start\s+" + marker + r":(ct-[\w-]+):[^?]*\?>(.*?)"
        r"<\?ezd-review-end\s+" + marker + r"\s*\?>",
        re.DOTALL,
    )
    parts = list(pattern.finditer(text))
    if not parts:
        raise ContentError(f"No tracked change with id {suggestion_id!r}")
    new = text
    for part in reversed(parts):
        kind, body = part.group(1), part.group(2)
        keep = (kind in ("ct-ins", "ct-move-to")) == accept
        new = new[: part.start()] + (body if keep else "") + new[part.end() :]
    action = "accepted" if accept else "rejected"
    return new, {
        "suggestion_id": suggestion_id,
        "action": action,
        "changes": len(parts),
    }
