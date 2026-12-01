"""Records from Heretto's review store, which holds Review panel comment text,
replies and status. A document's XML holds only the anchors that place them.

A suggestion (tracked change) is a card in the same store, a record of type
``tracked_change`` whose ID is the suggestion's change ID, so people comment
on a suggestion by replying to its card. Heretto's editor creates the card
when it makes the suggestion, but not for one written over REST, so the
server makes the agent's cards itself (workflow._make_cards; see
docs/internal/heretto-suggestion-comments-2026-11.md).

The store's REST API answers many failures with an empty 200, so every write
has to be proved from what comes back, or by reading the store again.

A record's lifecycle follows Heretto's editor (see
docs/internal/heretto-comment-lifecycle-2026-11.md): a comment is resolved,
reopened or archived; archiving removes its anchor from the content and sets
the store status ``closed``, which the store marks ``archived``. Any other
status clears ``archived``. A suggestion's card is closed by accepting or
rejecting the suggestion: status ``accepted`` or ``rejected``, then
``closed``.

A whole-topic comment (add_topic_comment, experimental) is a comment record
with no anchor and no quoted text, whose text starts with TOPIC_PREFIX.
Heretto has no document-level comments, so its Review panel shows one as "Not
in content"; the prefix tells people, and list_comments, that it's deliberate.
"""

from __future__ import annotations

from typing import Optional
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
# The kinds of tracked change (as reviews.reviews names them), each of which
# has a card; editing.card_text gives a card's label and excerpt as Heretto's
# editor writes them.
SUGGESTION_TYPES = frozenset(
    (
        "insertion",
        "deletion",
        "moved from",
        "moved to",
        "split",
        "attribute added",
        "attribute removed",
        "attribute changed",
    )
)


# Starts the text of a whole-topic comment.
TOPIC_PREFIX = "[Whole topic]"


def topic_comment_text(text: str) -> str:
    """``text`` starting with TOPIC_PREFIX, added unless it's already there."""
    text = text.strip()
    return text if text.startswith(TOPIC_PREFIX) else f"{TOPIC_PREFIX} {text}"


def is_topic_comment(record: dict, anchored: set[str] | None) -> bool:
    """Whether ``record`` is a whole-topic comment: a comment with no quoted
    text and no anchor in the content (``anchored``: the comment anchors'
    IDs, None if unknown), whose text starts with TOPIC_PREFIX. A comment
    whose anchor was deleted keeps its quoted text, so it isn't one."""
    return (
        record["type"] == "comment"
        and not record["quote"].strip()
        and record["text"].startswith(TOPIC_PREFIX)
        and (anchored is None or record["id"] not in anchored)
    )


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


class CardChanged(ContentError):
    """A card update changed something besides the card's label and excerpt.
    PUT /comments/update rewrites whatever its body says, so this must be
    reported to the user, not retried."""


# What PUT /comments/update takes from a record (CommentsUtil.getCommentFrom
# into HibernateCommentApi.updateComment: text, suggestion, original text,
# archived, type and user). The editor's UpdateReviewRecord sends the whole
# record with only its text and original text changed; these keep the rest.
_KEPT_ATTRIBUTES = ("id", "type", "user", "archived")


def raw_record(xml: str, record_id: str) -> Optional[ET.Element]:
    """The store's own XML for one record, as GET /file/{id}/comments gives it."""
    return next(
        (r for r in ET.fromstring(xml).findall("record") if r.get("id") == record_id),
        None,
    )


def card_update(stored: ET.Element, label: str, excerpt: str) -> bytes:
    """The body for PUT /comments/update that changes a card's label and
    excerpt and nothing else: the record's id, type, user, archived flag and
    suggestion text are sent back exactly as the store has them (the route
    sets each from the body, and a missing user becomes the caller)."""
    record = ET.Element(
        "record", {k: stored.get(k) for k in _KEPT_ATTRIBUTES if stored.get(k)}
    )
    ET.SubElement(record, "comment").text = label
    ET.SubElement(record, "original_text").text = excerpt
    suggestion = stored.find("suggestion")
    if suggestion is not None:
        ET.SubElement(record, "suggestion").text = suggestion.text
    return ET.tostring(record, encoding="utf-8", xml_declaration=False)


def record_of(element: ET.Element) -> dict:
    return _record(element)


def open_comments(records: list[dict], anchored: set[str] | None = None) -> list[dict]:
    """The comments still to be dealt with, as the Review panel counts them
    for its "Resolve" action: comments not archived and not resolved. Each
    says whether it's a whole-topic comment (``anchored`` as for
    is_topic_comment)."""
    return [
        {**r, "whole_topic": is_topic_comment(r, anchored)}
        for r in records
        if r["type"] == "comment" and not r["archived"] and r["status"] != "resolved"
    ]


def _comment(record: dict, anchored: set[str] | None) -> dict:
    """A comment thread. Like the Review panel, an open comment whose anchor
    isn't in the content is "Not in content" (the store always says it is).
    whole_topic: a whole-topic comment, which has no anchor on purpose."""
    thread = {"kind": "comment", **record}
    if anchored is not None and record["status"] == "open" and not record["archived"]:
        thread["in_content"] = record["id"] in anchored
    thread["whole_topic"] = is_topic_comment(record, anchored)
    return thread


def _suggestions(anchors: list[dict]) -> dict[str, list[dict]]:
    """The tracked changes among ``anchors`` (from reviews.reviews), by ID in
    document order. A replacement's insertion and deletion share one ID."""
    found: dict[str, list[dict]] = {}
    for anchor in anchors:
        if anchor["type"] in SUGGESTION_TYPES:
            found.setdefault(anchor["id"], []).append(anchor)
    return found


def _change(parts: list[dict]) -> str:
    types = {p["type"] for p in parts}
    if types == {"insertion", "deletion"}:
        return "replacement"
    if types <= {"moved from", "moved to"}:
        return "move"
    return parts[0]["type"]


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
