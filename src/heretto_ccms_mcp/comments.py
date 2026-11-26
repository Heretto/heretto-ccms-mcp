"""Records from Heretto's review store, which holds Review panel comment text,
replies and status. A document's XML holds only the anchors that place them.

A suggestion (tracked change) is a card in the same store, a record of type
``tracked_change`` whose ID is the suggestion's change ID, so people comment
on a suggestion by replying to its card. Heretto's editor creates the card
when it makes the suggestion; one written over REST has none until one is
made for it (see docs/internal/heretto-suggestion-comments-2026-11.md).

The store's REST API answers many failures with an empty 200, so every write
has to be proved from what comes back, or by reading the store again.

A record's lifecycle follows Heretto's editor (see
docs/internal/heretto-comment-lifecycle-2026-11.md): a comment is resolved,
reopened or archived; archiving removes its anchor from the content and sets
the store status ``closed``, which the store marks ``archived``. Any other
status clears ``archived``. A suggestion's card is closed by accepting or
rejecting the suggestion: status ``accepted`` or ``rejected``, then
``closed``.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from .content import ContentError
from .documents import MAX_CONTENT_BYTES
from .reviews import reviews

# What an agent can do to a comment, as the Review panel's Resolve, Re-Open and
# Archive buttons do.
STATUS_CHOICES = ("open", "resolved", "archived")
# The statuses the store takes; "closed" is archived.
STATUSES = frozenset(("open", "resolved", "accepted", "rejected", "closed"))
ARCHIVED = "closed"
CARD = "tracked_change"
# What Heretto's editor writes on a suggestion's card, by the kind of change.
CARD_LABELS = {
    "insertion": "Add:",
    "deletion": "Delete:",
    "moved from": "Change Placeholder",
    "moved to": "Change Placeholder",
    "split": "Split",
    "attribute added": "Add Attribute",
    "attribute removed": "Remove Attribute:",
    "attribute changed": "Change Attribute:",
}


def _reply(element: ET.Element) -> dict:
    return {
        "id": element.get("id"),
        "author": element.get("user"),
        "created": element.get("created-dateTime"),
        "text": "".join(element.itertext()),
    }


def _record(element: ET.Element) -> dict:
    return {
        "id": element.get("id"),
        "type": element.get("type"),
        "status": element.get("status"),
        "author": element.get("user"),
        "created": element.get("created-dateTime"),
        "archived": element.get("archived") == "true",
        "text": element.findtext("comment") or "",
        "quote": element.findtext("original_text") or "",
        "in_content": element.findtext("inContent") == "true",
        "replies": [_reply(r) for r in element.findall("replies/reply")],
        "history": [
            {"status": s.get("to"), "by": s.get("by-user"), "at": s.get("dateTime")}
            for s in element.findall("history/status-set")
        ],
    }


def parse_records(xml: str) -> list[dict]:
    return [_record(r) for r in ET.fromstring(xml).findall("record")]


def _parse_one(xml: str, read, what: str) -> dict:
    try:
        item = read(ET.fromstring(xml))
    except ET.ParseError:
        item = {}
    if not item.get("id"):
        raise ContentError(f"Heretto didn't confirm the {what}")
    return item


def parse_record(xml: str) -> dict:
    """The one record a write returned, or ContentError if there's none."""
    return _parse_one(xml, _record, "comment change")


def parse_reply(xml: str) -> dict:
    """The reply a write returned, or ContentError if there's none."""
    return _parse_one(xml, _reply, "reply")


def open_comments(records: list[dict]) -> list[dict]:
    """The comments still to be dealt with, as the Review panel counts them
    for its "Resolve" action: comments not archived and not resolved."""
    return [
        r
        for r in records
        if r["type"] == "comment" and not r["archived"] and r["status"] != "resolved"
    ]


def _comment(record: dict, anchored: set[str] | None) -> dict:
    """A comment thread. Like the Review panel, an open comment whose anchor
    isn't in the content is "Not in content" (the store always says it is)."""
    thread = {"kind": "comment", **record}
    if anchored is not None and record["status"] == "open" and not record["archived"]:
        thread["in_content"] = record["id"] in anchored
    return thread


def _suggestions(anchors: list[dict]) -> dict[str, list[dict]]:
    """The tracked changes among ``anchors`` (from reviews.reviews), by ID in
    document order. A replacement's insertion and deletion share one ID."""
    found: dict[str, list[dict]] = {}
    for anchor in anchors:
        if anchor["type"] in CARD_LABELS:
            found.setdefault(anchor["id"], []).append(anchor)
    return found


def _change(parts: list[dict]) -> str:
    types = {p["type"] for p in parts}
    if types == {"insertion", "deletion"}:
        return "replacement"
    if types <= {"moved from", "moved to"}:
        return "move"
    return parts[0]["type"]


def card_text(anchors: list[dict], change_id: str) -> tuple[str, str]:
    """The label and excerpt Heretto's editor gives a suggestion's card. A
    replacement's card is for its insertion."""
    parts = _suggestions(anchors).get(change_id)
    if not parts:
        raise ContentError(f"No suggestion with id {change_id!r}")
    part = next((p for p in parts if p["type"] in ("insertion", "moved to")), parts[0])
    excerpt = part["text"]
    if part.get("attribute"):
        excerpt = f"{part.get('element') or ''} @{part['attribute']}".strip()
    return CARD_LABELS[part["type"]], excerpt


def _thread(change_id: str, parts: list[dict], card: dict | None) -> dict:
    text = {
        kind: " ".join(p["text"] for p in parts if p["type"] in kinds and p["text"])
        for kind, kinds in (
            ("suggested", ("insertion", "moved to")),
            ("deleted", ("deletion",)),
        )
    }
    thread = {
        "kind": "suggestion",
        "id": change_id,
        "change": _change(parts) if parts else None,
        "author": parts[0]["author"] if parts else card["author"],
        "created": parts[0]["created"] if parts else card["created"],
        "status": card["status"] if card else "open",
        "archived": card["archived"] if card else False,
        "in_content": bool(parts),
        "has_card": card is not None,
        "suggested_text": text["suggested"] or (card["quote"] if card else ""),
        "deleted_text": text["deleted"],
        "replies": card["replies"] if card else [],
        "history": card["history"] if card else [],
    }
    point = next((p for p in parts if p.get("attribute")), None)
    if point:
        thread["element"] = point.get("element")
        thread["attribute"] = point["attribute"]
        if "previous_value" in point:
            thread["previous_value"] = point["previous_value"]
    return thread


def threads(records: list[dict], anchors: list[dict] | None) -> list[dict]:
    """What the Review panel shows: comments, then suggestions with their
    replies. ``anchors`` are the document's review anchors (reviews.reviews),
    or None if the content couldn't be read, when only cards are listed. A
    suggestion with no card yet (has_card false) has no replies."""
    cards = {r["id"]: r for r in records if r["type"] == CARD}
    anchored = (
        None
        if anchors is None
        else {a["id"] for a in anchors if a["type"] == "comment"}
    )
    found = [_comment(r, anchored) for r in records if r["type"] != CARD]
    for change_id, parts in _suggestions(anchors or []).items():
        found.append(_thread(change_id, parts, cards.pop(change_id, None)))
    found.extend(_thread(card["id"], [], card) for card in cards.values())
    return found


async def read_threads(client, document_id: str) -> list[dict]:
    """A document's Review panel threads, read from the store and the content.
    Content too large to check gives the cards alone."""
    records = await client.get_comments(document_id)
    content = await client.get_document_content(document_id)
    anchors = reviews(content) if len(content) <= MAX_CONTENT_BYTES else None
    return threads(records, anchors)
