"""Comments and tracked changes stored in content as review markup.

Heretto's editor marks each comment range and tracked change with a pair of
processing instructions sharing an ID::

    <?ezd-review-start ID:TYPE:AUTHOR:EPOCH_MS?>text<?ezd-review-end ID?>

A replacement is an insertion and a deletion with the same ID; a move is a
``ct-move-from``/``ct-move-to`` pair; a split leaves its start at the end of
the first part and its end at the start of the second. A change to an
attribute is one processing instruction right before the element::

    <?ezd-review-change ID:TYPE:AUTHOR:EPOCH_MS:[att-name='x',prev-value='y']?>

Comment text, replies and resolved state live outside the content and aren't
available through the public API.

A write could silently drop other people's comments and suggestions, so writes
must keep everyone else's markup exactly as it was, and an agent may only add
well-formed markup under its own account. Its own suggestions it may withdraw
or update.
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
    "ct-split": "split",
    "comment": "comment",
}
POINT_TYPES = {
    "ct-att-ins": "attribute added",
    "ct-att-del": "attribute removed",
    "ct-att-update": "attribute changed",
}

_START = re.compile(r"<\?ezd-review-start\s+([^?]*?)\s*\?>")
_END = re.compile(r"<\?ezd-review-end\s+([^?]*?)\s*\?>")
_POINT = re.compile(r"<\?ezd-review-change\s+([^?]*?)\s*\?>")
_PARAMS = re.compile(r"\[([\w-]+='[^',=]*'(?:,[\w-]+='[^',=]*')*)\]")
_PARAM = re.compile(r"([\w-]+)='([^']*)'")
_NEXT_ELEMENT = re.compile(r"(?:\s|<\?[^?]*\?>)*<([^\s/>!?]+)")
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


def _points(text: str):
    """Each attribute change as (position after it, id, type, author, millis,
    params text, data)."""
    for m in _POINT.finditer(text):
        parts = m.group(1).split(":", 4)
        id_, kind, author, millis, params = (parts + [""] * 5)[:5]
        yield m.end(), id_, kind, author, millis, params, m.group(1)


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


def _params(params: str) -> dict[str, str]:
    return dict(_PARAM.findall(params))


def reviews(content: bytes) -> list[dict]:
    """The comments, tracked changes and attribute changes in ``content``, in
    document order."""
    text = content.decode("utf-8", errors="replace")
    found = [
        (
            pos,
            {
                "id": id_,
                "type": TYPES.get(kind, kind),
                "author": author,
                "created": _when(millis),
                "text": _covered(text, pos, id_),
            },
        )
        for pos, id_, kind, author, millis in _starts(text)
    ]
    for pos, id_, kind, author, millis, params, _ in _points(text):
        values = _params(params)
        element = _NEXT_ELEMENT.match(text, pos)
        entry = {
            "id": id_,
            "type": POINT_TYPES.get(kind, kind),
            "author": author,
            "created": _when(millis),
            "text": "",
            "attribute": values.get("att-name"),
            "element": element.group(1) if element else None,
        }
        if "prev-value" in values:
            entry["previous_value"] = values["prev-value"]
        found.append((pos, entry))
    return [entry for _, entry in sorted(found, key=lambda item: item[0])]


def _describe(key, author, text) -> str:
    id_, kind = key
    label = TYPES.get(kind, kind)
    covered = next(
        (
            r["text"]
            for r in reviews(text)
            if r["id"] == id_ and r["type"] == TYPES.get(kind, kind)
        ),
        "",
    )
    return f"{label} by {author or 'unknown'} on {covered!r}"


def _point_problem(kind: str, author: str, millis: str, params: str, account: str):
    if kind not in POINT_TYPES:
        return f"its type must be one of {', '.join(POINT_TYPES)}"
    if author.casefold() != account.casefold():
        return f"its author must be this agent's account ({account})"
    if not millis.isdigit():
        return "its time must be epoch milliseconds"
    if not _PARAMS.fullmatch(params):
        return "its parameters must look like [att-name='x',prev-value='y']"
    values = _params(params)
    if "att-name" not in values:
        return "it must name the attribute (att-name)"
    if kind != "ct-att-ins" and "prev-value" not in values:
        return "it must give the previous value (prev-value)"
    return None


def check_anchors(
    before: bytes, after: bytes, account: str, removable: frozenset | set = frozenset()
) -> None:
    """Refuse a write that drops or changes other people's review markup, or
    adds markup that is malformed or not by ``account``. The agent's own
    markup may be withdrawn or retimed, and markup whose IDs are in
    ``removable`` (a suggestion being accepted or rejected) may go."""
    old_text = before.decode("utf-8", errors="replace")
    new_text = after.decode("utf-8", errors="replace")
    old, new = _anchors(old_text), _anchors(new_text)
    old_ends, new_ends = _ends(old_text), _ends(new_text)
    old_points = {p[1]: p for p in _points(old_text)}
    new_points = {p[1]: p for p in _points(new_text)}

    def mine(author: str) -> bool:
        return author.casefold() == account.casefold()

    def kept(key) -> bool:
        if key[0] in removable or mine(old[key][0]):
            return True
        return new.get(key) == old[key] and new_ends.count(key[0]) >= old_ends.count(
            key[0]
        )

    lost = [_describe(key, old[key][0], before) for key in old if not kept(key)]
    for id_, (_, _, kind, author, _, params, data) in old_points.items():
        if id_ in removable or mine(author):
            continue
        if id_ not in new_points or new_points[id_][6] != data:
            name = _params(params).get("att-name", "?")
            label = POINT_TYPES.get(kind, kind)
            lost.append(f"{label} ({name}) by {author or 'unknown'}")
    if lost:
        raise ContentError(
            "This change would remove or alter review anchors (other people's "
            f"comments or suggestions): {'; '.join(sorted(set(lost)))}. Keep each "
            "<?ezd-review-start ...?>, <?ezd-review-end ...?> and "
            "<?ezd-review-change ...?> exactly as it was."
        )

    for (id_, kind), (author, millis) in new.items():
        if (id_, kind) in old and new[(id_, kind)] == old[(id_, kind)]:
            continue
        problem = None
        if not _ID.fullmatch(id_):
            problem = "its ID must be a UUID"
        elif kind not in TYPES:
            problem = f"its type must be one of {', '.join(TYPES)}"
        elif not mine(author):
            problem = f"its author must be this agent's account ({account})"
        elif not millis.isdigit():
            problem = "its time must be epoch milliseconds"
        elif id_ not in new_ends:
            problem = "it has no matching <?ezd-review-end ...?>"
        if problem:
            raise ContentError(f"New review anchor {id_}:{kind} is invalid: {problem}")
    for id_, (_, _, kind, author, millis, params, data) in new_points.items():
        if id_ in old_points and old_points[id_][6] == data:
            continue
        problem = (
            "its ID must be a UUID"
            if not _ID.fullmatch(id_)
            else _point_problem(kind, author, millis, params, account)
        )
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
