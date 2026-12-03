"""Comments and tracked changes stored in content as review markup.

Heretto's editor marks each comment range and tracked change with a pair of
processing instructions sharing an ID::

    <?ezd-review-start ID:TYPE:AUTHOR:EPOCH_MS?>text<?ezd-review-end ID?>

A replacement is an insertion and a deletion with the same ID; a move is a
``ct-move-from``/``ct-move-to`` pair; a split leaves its start at the end of
the first part and its end at the start of the second. A change to an
attribute is one processing instruction right before the element::

    <?ezd-review-change ID:TYPE:AUTHOR:EPOCH_MS:[att-name='x',prev-value='y']?>

Comment text, replies and resolved state live outside the content, in
Heretto's review store (see comments.py).

A write could silently drop other people's comments and suggestions, so writes
must keep everyone else's markup exactly as it was, and an agent may only add
well-formed markup under its own account. Its own suggestions it may withdraw
or update.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from html import unescape
from xml.parsers import expat

from lxml import etree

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

_START = re.compile(r"<\?ezd-review-start\s+(.*?)\s*\?>", re.S)
_END = re.compile(r"<\?ezd-review-end\s+(.*?)\s*\?>", re.S)
_POINT = re.compile(r"<\?ezd-review-change\s+(.*?)\s*\?>", re.S)
_PATTERNS = {
    "ezd-review-start": _START,
    "ezd-review-end": _END,
    "ezd-review-change": _POINT,
}
_PARAMS = re.compile(r"\[([\w-]+='[^',=]*'(?:,[\w-]+='[^',=]*')*)\]")
_PARAM = re.compile(r"([\w-]+)='([^']*)'")
_NEXT_ELEMENT = re.compile(rb"(?:\s|<\?.*?\?>)*<([^\s/>!?]+)", re.S)
_ID = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)
_TAG = re.compile(r"<[^>]*>")
# An element whose text comes from a key: empty, so shown by the key's name.
_KEYED = re.compile(
    r"<([\w:.-]+)\b[^>]*?\b(?:con)?keyref=(\"[^\"]*\"|'[^']*')[^>]*?"
    r"(?:/>|>\s*</\1\s*>)"
)
TEXT_LIMIT = 200


def _markup(content: bytes) -> list[tuple[str, str, int, int]]:
    """Review markup as (target, data, start, end) byte offsets, read by an XML
    parser, so text in comments or CDATA that looks like markup doesn't count.
    Content that doesn't parse is scanned by pattern instead."""
    found: list[tuple[str, str, int, int]] = []
    parser = expat.ParserCreate()
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def instruction(target: str, data: str) -> None:
        if target in _PATTERNS:
            start = parser.CurrentByteIndex
            found.append((target, data.strip(), start, content.index(b"?>", start) + 2))

    parser.ProcessingInstructionHandler = instruction
    try:
        parser.Parse(content, True)
    except (expat.ExpatError, ValueError):
        text = content.decode("utf-8", errors="replace")
        found = sorted(
            (
                (
                    target,
                    m.group(1),
                    len(text[: m.start()].encode()),
                    len(text[: m.end()].encode()),
                )
                for target, pattern in _PATTERNS.items()
                for m in pattern.finditer(text)
            ),
            key=lambda item: item[2],
        )
    return found


def _starts(markup):
    """Each start anchor as (end position, id, type, author, millis, start position)."""
    for target, data, start, end in markup:
        if target == "ezd-review-start":
            parts = data.split(":")
            id_, kind = (parts + ["", ""])[:2]
            author, _, millis = ":".join(parts[2:]).rpartition(":")
            yield end, id_, kind, author, millis, start


def _points(markup):
    """Each attribute change as (end position, id, type, author, millis,
    params text, data)."""
    for target, data, start, end in markup:
        if target == "ezd-review-change":
            parts = data.split(":", 4)
            id_, kind, author, millis, params = (parts + [""] * 5)[:5]
            yield end, id_, kind, author, millis, params, data


def _anchors(markup) -> dict[tuple[str, str], tuple[str, str]]:
    """(id, type) -> (author, millis) for every start anchor."""
    return {(i, k): (a, ms) for _, i, k, a, ms, _ in _starts(markup)}


def _ends(markup) -> list[tuple[str, int]]:
    return [
        (data, start) for target, data, start, _ in markup if target == "ezd-review-end"
    ]


def _covered(content: bytes, markup, after_start: int, id_: str) -> str:
    end = next(
        (pos for i, pos in _ends(markup) if i == id_ and pos >= after_start), None
    )
    inner = content[after_start:end].decode("utf-8", errors="replace") if end else ""
    inner = _KEYED.sub(lambda m: f"[key:{m.group(2)[1:-1]}]", inner)
    words = " ".join(unescape(_TAG.sub("", inner)).split())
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
    markup = _markup(content)
    found = [
        (
            pos,
            {
                "id": id_,
                "type": TYPES.get(kind, kind),
                "author": author,
                "created": _when(millis),
                "text": _covered(content, markup, pos, id_),
            },
        )
        for pos, id_, kind, author, millis, _ in _starts(markup)
    ]
    for pos, id_, kind, author, millis, params, _ in _points(markup):
        values = _params(params)
        element = _NEXT_ELEMENT.match(content, pos)
        entry = {
            "id": id_,
            "type": POINT_TYPES.get(kind, kind),
            "author": author,
            "created": _when(millis),
            "text": "",
            "attribute": values.get("att-name"),
            "element": element.group(1).decode() if element else None,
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
    """Refuse a write that drops, changes or reorders other people's review
    markup, or adds markup that is malformed or not by ``account``. The agent's
    own markup may be withdrawn or retimed, and markup whose IDs are in
    ``removable`` (a suggestion being accepted or rejected) may go."""
    old_markup, new_markup = _markup(before), _markup(after)
    old, new = _anchors(old_markup), _anchors(new_markup)
    old_ends = [i for i, _ in _ends(old_markup)]
    new_end_positions = _ends(new_markup)
    new_ends = [i for i, _ in new_end_positions]
    new_starts = {(i, k): pos for _, i, k, _, _, pos in _starts(new_markup)}
    old_points = {p[1]: p for p in _points(old_markup)}
    new_points = {p[1]: p for p in _points(new_markup)}

    def mine(author: str) -> bool:
        return author.casefold() == account.casefold()

    def kept(key) -> bool:
        if key[0] in removable or mine(old[key][0]):
            return True
        if new.get(key) != old[key] or new_ends.count(key[0]) < old_ends.count(key[0]):
            return False
        # Still a range: it must end after it starts.
        return any(
            i == key[0] and pos > new_starts[key] for i, pos in new_end_positions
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
            "This change would remove, alter or reorder review anchors (other "
            f"people's comments or suggestions): {'; '.join(sorted(set(lost)))}. "
            "Keep each <?ezd-review-start ...?>, <?ezd-review-end ...?> and "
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


CLOSED_DISPOSITIONS = {"accepted", "completed", "duplicate", "rejected"}
CONTEXT_LIMIT = 100
_PARSER = etree.XMLParser(
    resolve_entities=False,
    no_network=True,
    load_dtd=False,
    huge_tree=False,
    strip_cdata=False,
    remove_comments=False,
)


def _draft_elements(content: bytes) -> list:
    """The <draft-comment> elements in ``content``, read with a real parser so
    look-alikes in comments or CDATA, odd quoting and nesting can't hide one."""
    try:
        root = etree.fromstring(content, _PARSER)
    except etree.XMLSyntaxError as e:
        raise ContentError(f"The content can't be read as XML ({e})") from None
    return [
        e
        for e in root.iter(etree.Element)
        if etree.QName(e).localname == "draft-comment"
    ]


def _identity(element) -> tuple:
    """Everything about a draft comment except its disposition: resolving it is
    the one change allowed to someone else's comment."""
    attributes = tuple(
        sorted((k, v) for k, v in element.attrib.items() if k != "disposition")
    )
    inner = (element.text or "") + "".join(
        etree.tostring(child, encoding="unicode", with_tail=True) for child in element
    )
    return element.get("author") or "", attributes, inner


def draft_comments(content: bytes) -> list[dict]:
    """The DITA draft comments in ``content``, with the text just before each."""
    found = []
    for element in _draft_elements(content):
        previous = element.getprevious()
        if previous is not None:
            context = previous.tail or ""
        else:
            parent = element.getparent()
            context = (parent.text if parent is not None else None) or ""
        context = " ".join(context.split())
        found.append(
            {
                "id": element.get("id"),
                "author": element.get("author"),
                "time": element.get("time"),
                "disposition": element.get("disposition"),
                "text": " ".join("".join(element.itertext()).split()),
                "after": context[-CONTEXT_LIMIT:],
            }
        )
    return found


def open_reviews(content: bytes) -> dict:
    """What still needs a decision in ``content``. The content doesn't say
    whether a comment is resolved, so any comment still present counts; the
    review store can say (WorkManager._open_reviews asks it)."""
    return {
        "reviews": reviews(content),
        "draft_comments": [
            c
            for c in draft_comments(content)
            if c["disposition"] not in CLOSED_DISPOSITIONS
        ],
    }


def check_draft_comments(before: bytes, after: bytes, account: str) -> None:
    """Refuse a write that removes or rewords someone else's draft comment.
    Changing its disposition (resolving it) is allowed."""

    def others(content):
        return sorted(
            _identity(e)
            for e in _draft_elements(content)
            if (e.get("author") or "").casefold() != account.casefold()
        )

    remaining = others(after)
    lost = []
    for item in others(before) if before else []:
        if item in remaining:
            remaining.remove(item)
        else:
            lost.append(f"by {item[0] or 'unknown'}: {item[2][:80]!r}")
    if lost:
        raise ContentError(
            "This change would remove or reword other people's draft comments "
            f"({'; '.join(lost)}). Keep them; to resolve one, change its "
            "disposition."
        )
    if remaining:
        names = sorted({author or "unknown" for author, _, _ in remaining})
        raise ContentError(
            f"New draft comments must be by this agent's account ({account}), not "
            f"{', '.join(names)}"
        )
