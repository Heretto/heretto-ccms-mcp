"""Comments and tracked changes stored in content as review anchors.

Heretto's editor marks each comment range and tracked change with a pair of
processing instructions sharing an ID::

    <?ezd-review-start ID:TYPE:AUTHOR:EPOCH_MS?>text<?ezd-review-end ID?>

A replacement is an insertion and a deletion with the same ID; a move is a
``ct-move-from``/``ct-move-to`` pair. Comment text, replies and resolved state
live outside the content and aren't available through the public API.

A whole-document write could silently drop other people's comments and
suggestions, so writes must keep every existing anchor, and an agent may only
add well-formed anchors under its own account.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from html import unescape

from .content import ContentError

TYPES = {
    "ct-ins": "insertion",
    "ct-del": "deletion",
    "ct-move-from": "moved from",
    "ct-move-to": "moved to",
    "comment": "comment",
}

_START = re.compile(r"<\?ezd-review-start\s+([^?]*?)\s*\?>")
_END = re.compile(r"<\?ezd-review-end\s+([^?]*?)\s*\?>")
_ID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_TAG = re.compile(r"<[^>]*>")
TEXT_LIMIT = 200


def _starts(text: str):
    """Each start anchor as (position after it, id, type, author, millis)."""
    for m in _START.finditer(text):
        parts = m.group(1).split(":")
        id_, kind = (parts + ["", ""])[:2]
        author, _, millis = ":".join(parts[2:]).rpartition(":")
        yield m.end(), id_, kind, author, millis


def _anchors(text: str) -> dict[tuple[str, str], tuple[str, str]]:
    """(id, type) -> (author, millis) for every start anchor."""
    return {(i, k): (a, ms) for _, i, k, a, ms in _starts(text)}


def _ends(text: str) -> list[str]:
    return [m.group(1) for m in _END.finditer(text)]


def _covered(text: str, after_start: int, id_: str) -> str:
    end = text.find(f"<?ezd-review-end {id_}", after_start)
    inner = text[after_start:end] if end >= 0 else ""
    words = " ".join(unescape(_TAG.sub("", _START.sub("", inner))).split())
    return words if len(words) <= TEXT_LIMIT else words[:TEXT_LIMIT] + "…"


def _when(millis: str) -> str | None:
    if not millis.isdigit():
        return None
    moment = datetime.fromtimestamp(int(millis) / 1000, tz=timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def reviews(content: bytes) -> list[dict]:
    """The comments and tracked changes anchored in ``content``, in order."""
    text = content.decode("utf-8", errors="replace")
    return [
        {
            "id": id_,
            "type": TYPES.get(kind, kind),
            "author": author,
            "created": _when(millis),
            "text": _covered(text, pos, id_),
        }
        for pos, id_, kind, author, millis in _starts(text)
    ]


def _describe(key, author, text) -> str:
    id_, kind = key
    label = TYPES.get(kind, kind)
    covered = next((r["text"] for r in reviews(text) if r["id"] == id_), "")
    return f"{label} by {author or 'unknown'} on {covered!r}"


def check_anchors(
    before: bytes, after: bytes, account: str, removable: frozenset | set = frozenset()
) -> None:
    """Refuse a write that drops or changes existing review anchors, or adds
    anchors that are malformed or not by ``account``. Anchors whose IDs are in
    ``removable`` (a suggestion being accepted or rejected) may go."""
    old_text = before.decode("utf-8", errors="replace")
    new_text = after.decode("utf-8", errors="replace")
    old, new = _anchors(old_text), _anchors(new_text)
    old_ends, new_ends = _ends(old_text), _ends(new_text)

    def kept(key) -> bool:
        if key[0] in removable:
            return True
        return new.get(key) == old[key] and new_ends.count(key[0]) >= old_ends.count(
            key[0]
        )

    lost = [_describe(key, old[key][0], before) for key in old if not kept(key)]
    if lost:
        raise ContentError(
            "This change would remove or alter review anchors (other people's "
            f"comments or suggestions): {'; '.join(sorted(set(lost)))}. Keep each "
            "<?ezd-review-start ...?> and <?ezd-review-end ...?> exactly as it was."
        )

    old_ids = {id_ for id_, _ in old}
    for (id_, kind), (author, millis) in new.items():
        if id_ in old_ids:
            continue
        problem = None
        if not _ID.fullmatch(id_):
            problem = "its ID must be a UUID"
        elif kind not in TYPES:
            problem = f"its type must be one of {', '.join(TYPES)}"
        elif author.casefold() != account.casefold():
            problem = f"its author must be this agent's account ({account})"
        elif not millis.isdigit():
            problem = "its time must be epoch milliseconds"
        elif id_ not in new_ends:
            problem = "it has no matching <?ezd-review-end ...?>"
        if problem:
            raise ContentError(f"New review anchor {id_}:{kind} is invalid: {problem}")


_DRAFT = re.compile(r"<draft-comment\b([^>]*)>(.*?)</draft-comment>", re.DOTALL)
_ATTR = re.compile(r'([\w:-]+)="([^"]*)"')
_ELEMENT_TAG = re.compile(r"<(?![?!])[^>]*>")
CONTEXT_LIMIT = 100


def draft_comments(content: bytes) -> list[dict]:
    """The DITA draft comments in ``content``, with the text just before each."""
    text = content.decode("utf-8", errors="replace")
    found = []
    for m in _DRAFT.finditer(text):
        attrs = {k: unescape(v) for k, v in _ATTR.findall(m.group(1))}
        before = text[: m.start()]
        last_tag = None
        for last_tag in _ELEMENT_TAG.finditer(before):
            pass
        context = before[last_tag.end() if last_tag else 0 :]
        context = " ".join(unescape(_TAG.sub("", context)).split())
        found.append(
            {
                "id": attrs.get("id"),
                "author": attrs.get("author"),
                "time": attrs.get("time"),
                "disposition": attrs.get("disposition"),
                "text": " ".join(unescape(_TAG.sub("", m.group(2))).split()),
                "after": context[-CONTEXT_LIMIT:],
            }
        )
    return found


def check_draft_comments(before: bytes, after: bytes, account: str) -> None:
    """Refuse a write that removes or rewords someone else's draft comment.
    Changing its disposition (resolving it) is allowed."""

    def others(content):
        return sorted(
            (c["author"] or "", c["text"])
            for c in draft_comments(content)
            if (c["author"] or "").casefold() != account.casefold()
        )

    remaining = others(after)
    lost = []
    for item in others(before):
        if item in remaining:
            remaining.remove(item)
        else:
            lost.append(f"by {item[0] or 'unknown'}: {item[1][:80]!r}")
    if lost:
        raise ContentError(
            "This change would remove or reword other people's draft comments "
            f"({'; '.join(lost)}). Keep them; to resolve one, change its "
            "disposition."
        )
